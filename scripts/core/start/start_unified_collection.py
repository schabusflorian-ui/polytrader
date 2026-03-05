#!/usr/bin/env python3
"""
Unified Data Collection Service

Manages all data collection services with health checks and auto-restart:
- Real-time OHLCV collection via WebSocket
- Orderbook snapshot collection
- Market discovery refresh

Features:
- Automatic restart of failed collectors
- Health monitoring and logging
- Graceful shutdown handling
- Configurable collection parameters

Usage:
    # Start all collectors
    python scripts/core/start/start_unified_collection.py

    # Start specific collectors
    python scripts/core/start/start_unified_collection.py --collectors ohlcv,orderbook

    # Dry run (show what would be started)
    python scripts/core/start/start_unified_collection.py --dry-run
"""

# Early debug output before any imports that might fail
import sys
print("[COLLECTION] Script starting...", flush=True)
print(f"[COLLECTION] Python: {sys.version}", flush=True)
print(f"[COLLECTION] sys.path: {sys.path[:3]}...", flush=True)

import argparse
import asyncio
import os
import signal
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

print("[COLLECTION] Standard imports OK", flush=True)

sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent / "src"))
print(f"[COLLECTION] Added to path: {Path(__file__).parent.parent.parent.parent / 'src'}", flush=True)

try:
    from polytrader.core.config import get_settings
    print("[COLLECTION] Imported config", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing config: {e}", flush=True)
    raise

try:
    from polytrader.core.logging import get_logger, setup_logging
    print("[COLLECTION] Imported logging", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing logging: {e}", flush=True)
    raise

try:
    from polytrader.data.storage import get_database
    print("[COLLECTION] Imported storage", flush=True)
except Exception as e:
    print(f"[COLLECTION] ERROR importing storage: {e}", flush=True)
    raise

print("[COLLECTION] All imports successful", flush=True)

logger = get_logger(__name__)


class CollectorStatus(Enum):
    """Status of a collector."""
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    FAILED = "failed"
    RESTARTING = "restarting"


@dataclass
class CollectorStats:
    """Statistics for a collector."""
    start_count: int = 0
    restart_count: int = 0
    last_start: Optional[datetime] = None
    last_error: Optional[str] = None
    last_error_time: Optional[datetime] = None
    data_points_collected: int = 0


@dataclass
class CollectorConfig:
    """Configuration for a collector."""
    name: str
    enabled: bool = True
    start_func: Optional[Callable] = None
    restart_delay_seconds: int = 30
    max_restarts_per_hour: int = 5
    health_check_interval_seconds: int = 60


@dataclass
class TieredOrderbookConfig:
    """Configuration for tiered orderbook collection strategy.

    Implements smart 3-tier collection focusing on high-value markets
    instead of blindly collecting all markets at the same frequency.

    Tier 1: Top liquidity markets (highest volume) - collected frequently
    Tier 2: Medium liquidity markets - collected less frequently
    Tier 3: Signal-generating markets - collected to support active trades
    """

    enabled: bool = False
    """Enable tiered collection (vs flat single-tier collection)."""

    # Tier 1: High liquidity markets (top by 24h volume)
    tier1_limit: int = 200
    """Number of top markets by volume for tier 1."""

    tier1_interval_seconds: int = 300
    """Collection interval for tier 1 (default: 5 minutes)."""

    # Tier 2: Medium liquidity markets (next by 24h volume)
    tier2_limit: int = 300
    """Number of markets for tier 2 (ranks 201-500 by volume)."""

    tier2_interval_seconds: int = 900
    """Collection interval for tier 2 (default: 15 minutes)."""

    # Tier 3: Signal-generating markets (dynamic based on recent signals)
    tier3_enabled: bool = True
    """Enable tier 3 (markets with recent signals)."""

    tier3_interval_seconds: int = 600
    """Collection interval for tier 3 (default: 10 minutes)."""

    tier3_lookback_hours: int = 24
    """Lookback window for finding markets with recent signals."""

    # Safety caps
    total_limit: int = 500
    """Maximum total markets across all tiers (safety cap)."""


class UnifiedCollectionService:
    """Manages multiple data collection services."""

    def __init__(
        self,
        ohlcv_enabled: bool = True,
        orderbook_enabled: bool = True,
        market_discovery_enabled: bool = True,
        ohlcv_limit: int = 0,  # 0 = no limit (all active markets)
        ohlcv_interval_minutes: int = 5,
        orderbook_limit: int = 0,  # 0 = no limit (all active markets)
        orderbook_interval_seconds: int = 300,
        market_discovery_interval_minutes: int = 15,
        min_liquidity_usd: float = 500,  # Minimum liquidity to track
        min_volume_24h: float = 0,  # Minimum 24h volume (0 = include all with liquidity)
        tiered_orderbook_config: Optional[TieredOrderbookConfig] = None,
        rest_ohlcv_limit: int = 0,
        rest_ohlcv_interval_minutes: int = 30,
        rest_ohlcv_rate: float = 5.0,
    ):
        """Initialize unified collection service.

        Args:
            ohlcv_enabled: Enable OHLCV collection.
            orderbook_enabled: Enable orderbook collection.
            market_discovery_enabled: Enable periodic market discovery.
            ohlcv_limit: Max markets for OHLCV (0 = no limit, collect all active).
            ohlcv_interval_minutes: OHLCV bar interval.
            orderbook_limit: Max markets for orderbook (0 = no limit, collect all active).
            orderbook_interval_seconds: Orderbook snapshot interval.
            market_discovery_interval_minutes: Market discovery interval.
            min_liquidity_usd: Minimum liquidity threshold for collection.
            min_volume_24h: Minimum 24h volume threshold (0 = include markets with liquidity).
            tiered_orderbook_config: Optional tiered orderbook collection configuration.
            rest_ohlcv_limit: Max markets for REST OHLCV polling (0 = disabled).
            rest_ohlcv_interval_minutes: Minutes between REST OHLCV cycles.
            rest_ohlcv_rate: Max requests/second for REST OHLCV polling.
        """
        self.database = get_database()
        self.settings = get_settings()
        self.running = False

        # Tiered orderbook configuration
        self.tiered_orderbook_config = tiered_orderbook_config or TieredOrderbookConfig()

        # Collector configurations
        self.collectors = {
            "ohlcv": CollectorConfig(
                name="OHLCV Real-time",
                enabled=ohlcv_enabled,
                restart_delay_seconds=30,
                max_restarts_per_hour=5,
            ),
            "orderbook": CollectorConfig(
                name="Orderbook Snapshots",
                enabled=orderbook_enabled,
                restart_delay_seconds=30,
                max_restarts_per_hour=5,
            ),
            "market_discovery": CollectorConfig(
                name="Market Discovery",
                enabled=market_discovery_enabled,
                restart_delay_seconds=60,
                max_restarts_per_hour=3,
            ),
            "rest_ohlcv": CollectorConfig(
                name="REST OHLCV Polling",
                enabled=rest_ohlcv_limit > 0,
                restart_delay_seconds=60,
                max_restarts_per_hour=3,
            ),
        }

        # Collector parameters
        self.ohlcv_limit = ohlcv_limit
        self.ohlcv_interval = ohlcv_interval_minutes
        self.orderbook_limit = orderbook_limit
        self.orderbook_interval = orderbook_interval_seconds
        self.market_discovery_interval = market_discovery_interval_minutes
        self.min_liquidity_usd = min_liquidity_usd
        self.min_volume_24h = min_volume_24h
        self.rest_ohlcv_limit = rest_ohlcv_limit
        self.rest_ohlcv_interval = rest_ohlcv_interval_minutes
        self.rest_ohlcv_rate = rest_ohlcv_rate

        # Track WS-subscribed market IDs for REST tier exclusion
        self._ws_market_ids: set[str] = set()

        # Collector state
        self.collector_status: dict[str, CollectorStatus] = {}
        self.collector_stats: dict[str, CollectorStats] = {}
        self.collector_tasks: dict[str, Optional[asyncio.Task]] = {}

        # Initialize state
        for name in self.collectors:
            self.collector_status[name] = CollectorStatus.STOPPED
            self.collector_stats[name] = CollectorStats()
            self.collector_tasks[name] = None

        # Restart tracking (for rate limiting)
        self.restart_times: dict[str, list[datetime]] = {name: [] for name in self.collectors}

        # Tiered orderbook tracking
        self.tier_last_run: dict[str, Optional[datetime]] = {
            "tier1": None,
            "tier2": None,
            "tier3": None,
        }
        self.tier_stats: dict[str, dict] = {
            "tier1": {"markets_attempted": 0, "snapshots_collected": 0, "last_run": None},
            "tier2": {"markets_attempted": 0, "snapshots_collected": 0, "last_run": None},
            "tier3": {"markets_attempted": 0, "snapshots_collected": 0, "last_run": None},
        }

        # Sync event - triggered after discovery to refresh subscriptions
        self._refresh_subscriptions_event = asyncio.Event()

        # Shared WebSocket client — connected eagerly at startup so the health
        # endpoint reports connection status immediately, even before markets
        # are discovered.  The OHLCV collector reuses this client for subscriptions.
        self._websocket_client = None  # type: ignore[assignment]  # set in start()
        self._ws_listen_task: Optional[asyncio.Task] = None

        logger.info(
            "unified_collection_initialized",
            ohlcv_enabled=ohlcv_enabled,
            orderbook_enabled=orderbook_enabled,
            market_discovery_enabled=market_discovery_enabled,
            ohlcv_limit=ohlcv_limit if ohlcv_limit > 0 else "unlimited",
            orderbook_limit=orderbook_limit if orderbook_limit > 0 else "unlimited",
            min_liquidity_usd=min_liquidity_usd,
        )

    async def start(self) -> None:
        """Start all enabled collectors."""
        self.running = True

        print("=" * 80)
        print("UNIFIED DATA COLLECTION SERVICE")
        print("=" * 80)
        print()
        print(f"  OHLCV limit: {self.ohlcv_limit if self.ohlcv_limit > 0 else 'unlimited'} markets")
        print(f"  Orderbook limit: {self.orderbook_limit if self.orderbook_limit > 0 else 'unlimited'} markets")
        print(f"  Min liquidity: ${self.min_liquidity_usd:,.0f}")
        print()
        # Print enabled collectors
        for name, config in self.collectors.items():
            status = "ENABLED" if config.enabled else "DISABLED"
            print(f"  [{status}] {config.name}")
        print()
        print("=" * 80)
        print()

        # Connect WebSocket eagerly so the /health/websocket endpoint reports
        # connection status immediately, before markets are discovered.
        if self.collectors.get("ohlcv", CollectorConfig(name="", enabled=False)).enabled:
            try:
                from polytrader.data.polymarket.websocket_client import WebSocketClient
                self._websocket_client = WebSocketClient()
                await self._websocket_client.connect(channel="market")
                self._ws_listen_task = asyncio.create_task(self._websocket_client.listen())
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] WebSocket connected eagerly (ready for subscriptions)", flush=True)
                logger.info("websocket_connected_eagerly", message="WebSocket connected at startup; subscriptions will be added when markets are discovered")
            except Exception as e:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] WebSocket eager connect failed: {e} (will retry in OHLCV collector)", flush=True)
                logger.warning("websocket_eager_connect_failed", error=str(e))
                self._websocket_client = None

        # Start collectors
        tasks = []
        for name, config in self.collectors.items():
            if config.enabled:
                task = asyncio.create_task(self._run_collector(name))
                tasks.append(task)

        # Start health monitor
        health_task = asyncio.create_task(self._health_monitor())
        tasks.append(health_task)

        # Wait for all tasks
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            logger.info("unified_collection_cancelled")

    async def stop(self) -> None:
        """Stop all collectors gracefully."""
        self.running = False

        # Cancel all tasks
        for name, task in self.collector_tasks.items():
            if task and not task.done():
                task.cancel()
                try:
                    await asyncio.wait_for(task, timeout=5.0)
                except (asyncio.CancelledError, asyncio.TimeoutError):
                    pass

        # Disconnect shared WebSocket
        if self._ws_listen_task and not self._ws_listen_task.done():
            self._ws_listen_task.cancel()
        if self._websocket_client:
            try:
                await self._websocket_client.disconnect()
            except Exception:
                pass

        logger.info("unified_collection_stopped")
        self._print_final_stats()

    async def _run_collector(self, name: str) -> None:
        """Run a collector with auto-restart on failure."""
        config = self.collectors[name]

        while self.running:
            try:
                self.collector_status[name] = CollectorStatus.STARTING
                self.collector_stats[name].start_count += 1
                self.collector_stats[name].last_start = datetime.now(timezone.utc)

                logger.info(f"collector_starting", collector=name)
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Starting {config.name}...", flush=True)

                # Run the actual collector
                if name == "ohlcv":
                    await self._run_ohlcv_collector()
                elif name == "orderbook":
                    await self._run_orderbook_collector()
                elif name == "market_discovery":
                    await self._run_market_discovery()
                elif name == "rest_ohlcv":
                    await self._run_rest_ohlcv_collector()

            except asyncio.CancelledError:
                self.collector_status[name] = CollectorStatus.STOPPED
                break

            except Exception as e:
                self.collector_status[name] = CollectorStatus.FAILED
                self.collector_stats[name].last_error = str(e)
                self.collector_stats[name].last_error_time = datetime.now(timezone.utc)

                logger.error(
                    "collector_failed",
                    collector=name,
                    error=str(e),
                    exc_info=True,
                )

                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] ERROR: {config.name} failed: {e}")

                # Check restart rate limit
                if not self._can_restart(name):
                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {config.name}: Too many restarts, waiting...")
                    await asyncio.sleep(300)  # Wait 5 minutes before trying again
                    continue

                # Restart with delay
                self.collector_status[name] = CollectorStatus.RESTARTING
                self.collector_stats[name].restart_count += 1
                self.restart_times[name].append(datetime.now(timezone.utc))

                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Restarting {config.name} in {config.restart_delay_seconds}s...")
                await asyncio.sleep(config.restart_delay_seconds)

        self.collector_status[name] = CollectorStatus.STOPPED

    def _can_restart(self, name: str) -> bool:
        """Check if collector can be restarted (rate limiting)."""
        config = self.collectors[name]
        cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
        recent_restarts = [t for t in self.restart_times[name] if t > cutoff]
        self.restart_times[name] = recent_restarts  # Cleanup old entries
        return len(recent_restarts) < config.max_restarts_per_hour

    def _get_active_markets(self, limit: int = 0) -> list[tuple[str, str, str]]:
        """Get active markets meeting quality thresholds.

        Returns (market_id, outcome_id, clob_token_id). Use clob_token_id for
        WebSocket subscriptions and CLOB API calls; use outcome_id for DB lookups.

        If the strict filter (liquidity >= min_liquidity OR volume_24h > min_volume)
        returns no rows, runs a fallback query: open markets with clob_token_id only.
        That allows OHLCV/orderbook collection to start before discovery has populated
        liquidity/volume_24h (e.g. fresh Railway deploy).
        """
        from polytrader.data.storage import MarketRepository, OutcomeRepository
        from sqlalchemy import text

        market_outcomes: list[tuple[str, str, str]] = []

        with self.database.session() as session:
            # Strict: require liquidity or volume so we prefer liquid markets; exclude ended markets
            query = text("""
                SELECT DISTINCT m.id, m.slug, m.liquidity, m.volume_24h, o.id as outcome_id, o.clob_token_id
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                AND (m.end_date IS NULL OR m.end_date > NOW())
                AND o.clob_token_id IS NOT NULL
                AND (
                    COALESCE(m.liquidity, 0) >= :min_liquidity
                    OR COALESCE(m.volume_24h, 0) > :min_volume
                )
                ORDER BY m.volume_24h DESC NULLS LAST, m.liquidity DESC NULLS LAST
            """)
            params = {
                "min_liquidity": self.min_liquidity_usd,
                "min_volume": self.min_volume_24h,
            }
            if limit > 0:
                query = text(str(query) + " LIMIT :limit")
                params["limit"] = int(limit)
            result = session.execute(query, params)
            for row in result:
                market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))

            # Fallback: if no markets pass liquidity/volume filter (e.g. fresh DB), use open + clob only
            if not market_outcomes:
                fallback = text("""
                    SELECT DISTINCT m.id, m.slug, m.liquidity, m.volume_24h, o.id as outcome_id, o.clob_token_id
                    FROM markets m
                    JOIN outcomes o ON o.market_id = m.id
                    WHERE m.status = 'open'
                    AND (m.end_date IS NULL OR m.end_date > NOW())
                    AND o.clob_token_id IS NOT NULL
                    ORDER BY m.volume_24h DESC NULLS LAST, m.liquidity DESC NULLS LAST
                """)
                fallback_params = {}
                if limit > 0:
                    fallback = text(str(fallback) + " LIMIT :limit")
                    fallback_params["limit"] = int(limit)
                result_fallback = session.execute(fallback, fallback_params)
                for row in result_fallback:
                    market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))
                if market_outcomes:
                    logger.info(
                        "active_markets_fallback_used",
                        count=len(market_outcomes),
                        reason="strict liquidity/volume filter returned 0 rows",
                    )
        return market_outcomes

    def _get_tier1_markets(self) -> list[tuple[str, str, str]]:
        """Get tier 1 markets: Top N by 24h volume.

        Returns (market_id, outcome_id, clob_token_id).
        Expected success rate: 30-40% (high-volume markets more likely to have orderbooks).
        """
        from sqlalchemy import text

        market_outcomes: list[tuple[str, str, str]] = []
        limit = self.tiered_orderbook_config.tier1_limit

        with self.database.session() as session:
            # Debug: Check if we have any markets at all
            total_markets = session.execute(text("SELECT COUNT(*) FROM markets WHERE status = 'open'")).scalar()
            total_outcomes = session.execute(text("SELECT COUNT(*) FROM outcomes WHERE clob_token_id IS NOT NULL")).scalar()
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] TIER1 Debug: {total_markets} open markets, {total_outcomes} outcomes with clob_token_id", flush=True)

            # Try volume-based query first, fall back to recency if no volume data
            query_with_volume = text("""
                SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.volume_24h
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                AND (m.end_date IS NULL OR m.end_date > NOW())
                AND o.clob_token_id IS NOT NULL
                AND COALESCE(m.volume_24h, 0) > 0
                ORDER BY m.volume_24h DESC
                LIMIT :limit
            """)
            result = session.execute(query_with_volume, {"limit": limit})
            rows = result.fetchall()

            # If no results with volume, fall back to most recently updated markets
            if not rows:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] TIER1: No markets with volume_24h > 0, using recency fallback", flush=True)
                query_fallback = text("""
                    SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.updated_at
                    FROM markets m
                    JOIN outcomes o ON o.market_id = m.id
                    WHERE m.status = 'open'
                    AND (m.end_date IS NULL OR m.end_date > NOW())
                    AND o.clob_token_id IS NOT NULL
                    ORDER BY m.updated_at DESC
                    LIMIT :limit
                """)
                result = session.execute(query_fallback, {"limit": limit})
                rows = result.fetchall()

            for row in rows:
                market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))

        return market_outcomes

    def _get_tier2_markets(self) -> list[tuple[str, str, str]]:
        """Get tier 2 markets: Next N by 24h volume (after tier 1).

        Returns (market_id, outcome_id, clob_token_id).
        Expected success rate: 5-15% (medium-volume markets less likely to have deep orderbooks).
        """
        from sqlalchemy import text

        market_outcomes: list[tuple[str, str, str]] = []
        offset = self.tiered_orderbook_config.tier1_limit
        limit = self.tiered_orderbook_config.tier2_limit

        with self.database.session() as session:
            # Try volume-based query first, fall back to recency if no volume data
            query_with_volume = text("""
                SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.volume_24h
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                WHERE m.status = 'open'
                AND (m.end_date IS NULL OR m.end_date > NOW())
                AND o.clob_token_id IS NOT NULL
                AND COALESCE(m.volume_24h, 0) > 0
                ORDER BY m.volume_24h DESC
                LIMIT :limit OFFSET :offset
            """)
            result = session.execute(query_with_volume, {"limit": limit, "offset": offset})
            rows = result.fetchall()

            # If no results with volume, fall back to most recently updated markets
            if not rows:
                query_fallback = text("""
                    SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, m.updated_at
                    FROM markets m
                    JOIN outcomes o ON o.market_id = m.id
                    WHERE m.status = 'open'
                    AND (m.end_date IS NULL OR m.end_date > NOW())
                    AND o.clob_token_id IS NOT NULL
                    ORDER BY m.updated_at DESC
                    LIMIT :limit OFFSET :offset
                """)
                result = session.execute(query_fallback, {"limit": limit, "offset": offset})
                rows = result.fetchall()

            for row in rows:
                market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))

        return market_outcomes

    def _get_tier3_markets(self) -> list[tuple[str, str, str]]:
        """Get tier 3 markets: Markets with recent signals.

        Returns (market_id, outcome_id, clob_token_id).
        Ensures orderbook data exists for markets we're actively trading.
        """
        from sqlalchemy import text

        market_outcomes: list[tuple[str, str, str]] = []
        lookback_hours = self.tiered_orderbook_config.tier3_lookback_hours

        with self.database.session() as session:
            query = text(f"""
                SELECT DISTINCT m.id, o.id as outcome_id, o.clob_token_id, s.created_at
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                JOIN unified_signals s ON s.market_id = m.id
                WHERE m.status = 'open'
                AND (m.end_date IS NULL OR m.end_date > NOW())
                AND o.clob_token_id IS NOT NULL
                AND s.created_at > NOW() - INTERVAL '{lookback_hours} hours'
                ORDER BY s.created_at DESC
                LIMIT 100
            """)
            result = session.execute(query)
            for row in result:
                market_outcomes.append((row.id, row.outcome_id, str(row.clob_token_id)))

        return market_outcomes

    async def _run_ohlcv_collector(self) -> None:
        """Run OHLCV real-time collector."""
        from polytrader.data.ingestion import RealtimeIngestionService
        from polytrader.data.storage import MarketRepository, OutcomeRepository

        self.collector_status["ohlcv"] = CollectorStatus.RUNNING
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV collector task started, fetching markets...", flush=True)

        # Wait for markets (e.g. after discovery has run). Retry so Railway doesn't give up when OHLCV starts before discovery.
        market_outcomes: list[tuple[str, str, str]] = []
        wait_attempts, max_wait_attempts = 0, 10  # ~5 min at 30s each
        while self.running and wait_attempts < max_wait_attempts:
            try:
                market_outcomes = self._get_active_markets(limit=self.ohlcv_limit)
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV _get_active_markets returned {len(market_outcomes)} markets", flush=True)
            except Exception as e:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV _get_active_markets failed: {e}", flush=True)
                logger.exception("ohlcv_get_active_markets_error")
                market_outcomes = []
            if market_outcomes:
                break
            wait_attempts += 1
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV waiting for markets (attempt {wait_attempts}/{max_wait_attempts})", flush=True)
            logger.info(
                "ohlcv_waiting_for_markets",
                attempt=wait_attempts,
                max_attempts=max_wait_attempts,
                message="No open markets with clob_token_id yet; waiting for discovery",
            )
            await asyncio.sleep(30)

        if not market_outcomes:
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV: no markets after wait, sleeping 60s", flush=True)
            logger.warning("ohlcv_no_markets", min_liquidity=self.min_liquidity_usd)
            await asyncio.sleep(60)
            return

        # Polymarket WebSocket expects assets_ids = CLOB token IDs, not our DB outcome ids
        subscription_list = [(m, ct) for m, _o, ct in market_outcomes]
        # Track WS market IDs so REST tier can exclude them
        self._ws_market_ids = {m for m, _o, _ct in market_outcomes}

        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV collector starting with {len(market_outcomes)} markets", flush=True)
        logger.info(
            "ohlcv_collector_starting",
            markets=len(market_outcomes),
            interval_minutes=self.ohlcv_interval,
            limit="unlimited" if self.ohlcv_limit == 0 else self.ohlcv_limit,
        )

        # Import and run the collector
        from collections import defaultdict
        from decimal import Decimal

        from polytrader.core.types import Timeframe
        from polytrader.data.storage import OHLCVBarRepository, OutcomeRepository

        ingestion = RealtimeIngestionService(self.database, websocket_client=self._websocket_client)
        price_buffer: dict[str, list[tuple[datetime, Decimal]]] = defaultdict(list)
        MAX_BUFFER_PER_OUTCOME = 10000  # Cap to prevent OOM if saves stall
        # Track last close price per outcome for gap-fill bars (illiquid markets)
        last_known_close: dict[str, tuple[Decimal, str, str]] = {}  # outcome_key → (price, outcome_id, market_id)
        last_save = datetime.now(timezone.utc)
        save_interval = timedelta(minutes=self.ohlcv_interval)
        first_price_logged = False

        async def handle_price(data: dict) -> None:
            """Handle price update."""
            nonlocal first_price_logged
            try:
                outcome_id = data.get("asset") or data.get("asset_id") or data.get("outcome_id") or data.get("token_id")
                price = data.get("price")

                if price is None:
                    price_changes = data.get("price_changes", [])
                    if price_changes:
                        price_data = price_changes[0]
                        price = price_data.get("price")
                        if not outcome_id:
                            outcome_id = price_data.get("asset_id")

                if outcome_id and price is not None:
                    buf = price_buffer[outcome_id]
                    buf.append((datetime.now(timezone.utc), Decimal(str(price))))
                    # Prevent unbounded growth if bar saves are stalling
                    if len(buf) > MAX_BUFFER_PER_OUTCOME:
                        # Keep most recent half (preserves open/close accuracy)
                        price_buffer[outcome_id] = buf[len(buf) // 2:]
                    self.collector_stats["ohlcv"].data_points_collected += 1
                    if not first_price_logged:
                        first_price_logged = True
                        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV first price received (WebSocket OK)", flush=True)
                        logger.info(
                            "ohlcv_first_price_received",
                            outcome_id=str(outcome_id)[:32],
                            price=float(price),
                            message="WebSocket price updates are reaching the collector",
                        )

            except Exception as e:
                logger.debug("price_handler_error", error=str(e))

        async def save_bars() -> None:
            """Save OHLCV bars from buffer, with gap-fill for illiquid markets."""
            nonlocal last_save, price_buffer

            bars_created = 0
            keys = [str(k) for k, ticks in price_buffer.items() if ticks]
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV save_bars: {len(keys)} buffer keys, {len(last_known_close)} gap-fill candidates", flush=True)

            if not keys and not last_known_close:
                logger.debug("ohlcv_save_skipped", reason="no_ticks_and_no_history")
                return

            try:
                with self.database.session() as session:
                    bar_repo = OHLCVBarRepository(session)
                    outcome_repo = OutcomeRepository(session)

                    # Batch-resolve outcome keys (WebSocket sends id or clob_token_id) to avoid N queries and log flood
                    from sqlalchemy import or_
                    from polytrader.data.storage import OutcomeModel

                    outcomes_by_key: dict[str, OutcomeModel] = {}
                    if keys:
                        outcomes_list = (
                            session.query(OutcomeModel)
                            .filter(or_(OutcomeModel.id.in_(keys), OutcomeModel.clob_token_id.in_(keys)))
                            .all()
                        )
                        for o in outcomes_list:
                            outcomes_by_key[o.id] = o
                            if o.clob_token_id:
                                outcomes_by_key[str(o.clob_token_id)] = o

                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV outcome resolution: {len(outcomes_by_key)} resolved from {len(keys)} buffer keys", flush=True)

                    unresolved: list[str] = []
                    for outcome_id, ticks in list(price_buffer.items()):
                        if not ticks:
                            continue
                        # Lookup by str so int/str from WebSocket both work
                        outcome = outcomes_by_key.get(str(outcome_id))
                        if not outcome:
                            unresolved.append(str(outcome_id)[:32])
                            continue

                        prices = [p for _, p in ticks]
                        timestamps = [t for t, _ in ticks]

                        # Align timestamp to interval boundary (e.g., 14:03:17 → 14:00:00)
                        bar_start = timestamps[0].replace(second=0, microsecond=0)
                        bar_start = bar_start - timedelta(minutes=bar_start.minute % self.ohlcv_interval)

                        from polytrader.core.models import OHLCVBar

                        bar = OHLCVBar(
                            market_id=outcome.market_id,
                            outcome_id=outcome.id,
                            timeframe=Timeframe.MINUTE_5,
                            timestamp=bar_start,
                            open=prices[0],
                            high=max(prices),
                            low=min(prices),
                            close=prices[-1],
                            volume=Decimal(len(ticks)),
                        )
                        bar_repo.create_or_update(bar)
                        bars_created += 1
                        # Track last known close for gap-fill
                        last_known_close[str(outcome_id)] = (prices[-1], outcome.id, outcome.market_id)
                        price_buffer[outcome_id].clear()

                    # Gap-fill: create zero-volume bars for outcomes with no new ticks
                    # These represent illiquid periods where price didn't change.
                    # `keys` = outcomes that had ticks this interval.
                    # `last_known_close` = outcomes that previously had real bars.
                    # Gap-fill targets = last_known_close keys NOT in keys.
                    gap_bars = 0
                    keys_set = set(keys)
                    now = datetime.now(timezone.utc)
                    bar_start_now = now.replace(second=0, microsecond=0)
                    bar_start_now = bar_start_now - timedelta(minutes=bar_start_now.minute % self.ohlcv_interval)
                    for key, (last_price, oid, mid) in last_known_close.items():
                        if key in keys_set:
                            continue  # Already got a real bar this interval
                        try:
                            from polytrader.core.models import OHLCVBar as OHLCVBarModel
                            gap_bar = OHLCVBarModel(
                                market_id=mid,
                                outcome_id=oid,
                                timeframe=Timeframe.MINUTE_5,
                                timestamp=bar_start_now,
                                open=last_price,
                                high=last_price,
                                low=last_price,
                                close=last_price,
                                volume=Decimal("0"),  # Synthetic gap-fill bar
                            )
                            bar_repo.create_or_update(gap_bar)
                            gap_bars += 1
                        except Exception:
                            pass  # Unexpected error; skip this gap-fill bar

                    session.commit()
                    if gap_bars > 0:
                        logger.info("ohlcv_gap_fill_bars", count=gap_bars)

                logger.info(
                    "ohlcv_save_bars_run",
                    buffer_keys=len(keys),
                    resolved=len(outcomes_by_key),
                    bars_created=bars_created,
                    unresolved_sample=unresolved[:5] if unresolved else None,
                )
                if unresolved:
                    logger.warning(
                        "ohlcv_outcomes_unresolved",
                        count=len(unresolved),
                        sample=unresolved[:5],
                        message="Buffer keys not found in outcomes table (id or clob_token_id); check DB vs WebSocket ids",
                    )
                if bars_created > 0:
                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] OHLCV bars saved: {bars_created}", flush=True)
                    logger.info("ohlcv_bars_saved", count=bars_created)

            except Exception as e:
                logger.error(
                    "ohlcv_save_error",
                    error=str(e),
                    error_type=type(e).__name__,
                    message="OHLCV bar write failed; check DB schema (e.g. ohlcv_bars.symbol) and outcome resolution",
                    exc_info=True,
                )

        # Start ingestion (subscription_list uses CLOB token IDs for assets_ids)
        await ingestion.start(
            market_outcomes=subscription_list,
            on_price_update=handle_price,
        )

        # Run collection loop
        while self.running and self.collector_status["ohlcv"] == CollectorStatus.RUNNING:
            await asyncio.sleep(10)

            # Save bars periodically
            if datetime.now(timezone.utc) - last_save >= save_interval:
                await save_bars()
                last_save = datetime.now(timezone.utc)

    def _get_rest_ohlcv_markets(self, limit: int) -> list[tuple[str, str, str]]:
        """Get markets for REST OHLCV polling, prioritizing those with TMA data.

        Excludes markets already covered by WebSocket tier.

        Returns:
            List of (market_id, outcome_id, clob_token_id) tuples.
        """
        from sqlalchemy import text

        results: list[tuple[str, str, str]] = []
        ws_ids = list(self._ws_market_ids) if self._ws_market_ids else []

        with self.database.session() as session:
            query = text("""
                SELECT m.id, o.id AS outcome_id, o.clob_token_id,
                       COUNT(tma.trader_id) AS tma_count
                FROM markets m
                JOIN outcomes o ON o.market_id = m.id
                LEFT JOIN trader_market_activity tma ON tma.market_id = m.id
                WHERE m.status = 'open'
                  AND (m.end_date IS NULL OR m.end_date > NOW())
                  AND o.clob_token_id IS NOT NULL
                  AND (COALESCE(m.volume_24h, 0) > 0 OR EXISTS (
                      SELECT 1 FROM trader_market_activity tma2 WHERE tma2.market_id = m.id
                  ))
                  AND (CARDINALITY(:ws_ids) = 0 OR m.id != ALL(:ws_ids))
                GROUP BY m.id, o.id, o.clob_token_id
                ORDER BY tma_count DESC, m.volume_24h DESC NULLS LAST
                LIMIT :limit
            """)
            rows = session.execute(query, {
                "ws_ids": ws_ids,
                "limit": limit,
            })
            for row in rows:
                results.append((row.id, row.outcome_id, str(row.clob_token_id)))

        return results

    async def _run_rest_ohlcv_collector(self) -> None:
        """Collect OHLCV bars via REST API for markets not covered by WebSocket.

        Runs in a loop: each cycle fetches recent price history for up to
        rest_ohlcv_limit markets, converts to OHLCV bars, and stores in DB.
        Prioritizes markets with trader_market_activity (TMA/whale) data.
        """
        from decimal import Decimal

        from polytrader.core.types import Timeframe
        from polytrader.data.polymarket.clob_client import CLOBClient
        from polytrader.data.storage import OHLCVBarRepository
        from polytrader.core.models import OHLCVBar

        self.collector_status["rest_ohlcv"] = CollectorStatus.RUNNING
        clob = CLOBClient()
        cycle_interval = timedelta(minutes=self.rest_ohlcv_interval)
        sleep_between_calls = 1.0 / self.rest_ohlcv_rate  # e.g. 0.2s at 5 req/s

        logger.warning(
            "rest_ohlcv_collector_started",
            limit=self.rest_ohlcv_limit,
            interval_minutes=self.rest_ohlcv_interval,
            rate=self.rest_ohlcv_rate,
        )

        while self.running and self.collector_status["rest_ohlcv"] == CollectorStatus.RUNNING:
            cycle_start = datetime.now(timezone.utc)
            bars_stored = 0
            markets_fetched = 0
            markets_empty = 0
            errors = 0

            try:
                # Wait briefly for WS collector to populate _ws_market_ids
                if not self._ws_market_ids:
                    await asyncio.sleep(60)

                markets = self._get_rest_ohlcv_markets(self.rest_ohlcv_limit)
                if not markets:
                    logger.info("rest_ohlcv_no_markets")
                    await asyncio.sleep(60)
                    continue

                # 24-hour lookback to catch sporadic traders (many TMA markets
                # trade only a few times per day and miss a 2h window)
                lookback_ts = int((cycle_start - timedelta(hours=24)).timestamp())

                batch_bars: list = []
                BATCH_SIZE = 50  # Flush to DB every 50 markets

                for market_id, outcome_id, clob_token_id in markets:
                    if not self.running:
                        break

                    try:
                        # startTs/endTs and interval are mutually exclusive (interval is
                        # omitted by clob_client when start_ts/end_ts are provided).
                        # fidelity=5 → 5-min snapshots; 288 points per 24h window.
                        # Gives enough resolution to compute proper OHLC per hour bucket.
                        history = await clob.get_price_history_async(
                            token_id=clob_token_id,
                            start_ts=lookback_ts,
                            end_ts=int(cycle_start.timestamp()),
                            fidelity=5,  # 5-minute resolution; aggregated to 1h below
                        )
                        markets_fetched += 1

                        if not history:
                            markets_empty += 1
                            await asyncio.sleep(sleep_between_calls)
                            continue

                        # Aggregate minute-level snapshots into hourly bars.
                        # Group by hour boundary, compute proper OHLC.
                        hourly: dict[str, dict] = {}  # key: hour ISO string
                        for entry in history:
                            ts_value = entry.get("t") or entry.get("timestamp", 0)
                            price_value = entry.get("p") or entry.get("price", 0)
                            if not ts_value or not price_value:
                                continue

                            timestamp = datetime.fromtimestamp(ts_value, tz=timezone.utc)
                            hour_ts = timestamp.replace(minute=0, second=0, microsecond=0)
                            price = Decimal(str(price_value))

                            key = hour_ts.isoformat()
                            if key not in hourly:
                                hourly[key] = {
                                    "hour_ts": hour_ts,
                                    "open": price,
                                    "high": price,
                                    "low": price,
                                    "close": price,
                                    "tick_count": 1,
                                }
                            else:
                                bar = hourly[key]
                                bar["high"] = max(bar["high"], price)
                                bar["low"] = min(bar["low"], price)
                                bar["close"] = price  # last tick = close
                                bar["tick_count"] += 1

                        for bar_data in hourly.values():
                            batch_bars.append(OHLCVBar(
                                market_id=market_id,
                                outcome_id=outcome_id,
                                timestamp=bar_data["hour_ts"],
                                timeframe=Timeframe.HOUR_1,
                                open=bar_data["open"],
                                high=bar_data["high"],
                                low=bar_data["low"],
                                close=bar_data["close"],
                                volume=Decimal(str(bar_data["tick_count"])),
                            ))

                    except Exception as e:
                        errors += 1
                        if errors <= 5:
                            logger.debug(
                                "rest_ohlcv_market_error",
                                market_id=market_id,
                                error=str(e),
                            )

                    # Flush batch to DB
                    if len(batch_bars) >= BATCH_SIZE:
                        # Deduplicate: API may return duplicate timestamps
                        deduped = {
                            (b.market_id, b.outcome_id, b.timestamp, b.timeframe): b
                            for b in batch_bars
                        }
                        unique_bars = list(deduped.values())
                        try:
                            with self.database.session() as session:
                                repo = OHLCVBarRepository(session)
                                repo.bulk_create_or_update(unique_bars)
                                session.commit()
                                bars_stored += len(unique_bars)
                        except Exception as e:
                            logger.warning("rest_ohlcv_batch_store_error", error=str(e))
                        batch_bars = []

                    await asyncio.sleep(sleep_between_calls)

                # Flush remaining bars
                if batch_bars:
                    deduped = {
                        (b.market_id, b.outcome_id, b.timestamp, b.timeframe): b
                        for b in batch_bars
                    }
                    unique_bars = list(deduped.values())
                    try:
                        with self.database.session() as session:
                            repo = OHLCVBarRepository(session)
                            repo.bulk_create_or_update(unique_bars)
                            session.commit()
                            bars_stored += len(unique_bars)
                    except Exception as e:
                        logger.warning("rest_ohlcv_batch_store_error", error=str(e))

            except Exception as e:
                logger.error("rest_ohlcv_cycle_error", error=str(e), exc_info=True)

            duration = (datetime.now(timezone.utc) - cycle_start).total_seconds()
            logger.warning(
                "rest_ohlcv_cycle_completed",
                markets_fetched=markets_fetched,
                markets_empty=markets_empty,
                bars_stored=bars_stored,
                errors=errors,
                duration_seconds=round(duration, 1),
            )
            self.collector_stats["rest_ohlcv"].data_points_collected += bars_stored

            # Sleep until next cycle
            elapsed = datetime.now(timezone.utc) - cycle_start
            remaining = cycle_interval - elapsed
            if remaining.total_seconds() > 0:
                await asyncio.sleep(remaining.total_seconds())

    async def _run_orderbook_collector(self) -> None:
        """Run orderbook snapshot collector with tiered collection support."""
        from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService

        self.collector_status["orderbook"] = CollectorStatus.RUNNING

        # Check if tiered collection is enabled
        if self.tiered_orderbook_config.enabled:
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook collector: TIERED mode enabled", flush=True)
            logger.info(
                "orderbook_tiered_mode_enabled",
                tier1_limit=self.tiered_orderbook_config.tier1_limit,
                tier2_limit=self.tiered_orderbook_config.tier2_limit,
                tier3_enabled=self.tiered_orderbook_config.tier3_enabled,
            )
            await self._run_tiered_orderbook_collector()
        else:
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook collector: FLAT mode (legacy)", flush=True)
            await self._run_flat_orderbook_collector()

    async def _run_flat_orderbook_collector(self) -> None:
        """Run orderbook collector in flat mode (original behavior)."""
        from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService

        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook collector task started, fetching markets...", flush=True)

        ingestion = OrderbookIngestionService(self.database)

        # Wait for markets (e.g. after discovery has run). Retry so Railway doesn't loop on empty DB.
        wait_attempts, max_wait_attempts = 0, 10  # ~5 min at 30s each
        market_outcomes: list[tuple[str, str, str]] = []
        while self.running and self.collector_status["orderbook"] == CollectorStatus.RUNNING and wait_attempts < max_wait_attempts:
            try:
                market_outcomes = self._get_active_markets(limit=self.orderbook_limit)
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook _get_active_markets returned {len(market_outcomes)} markets", flush=True)
            except Exception as e:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook _get_active_markets failed: {e}", flush=True)
                logger.exception("orderbook_get_active_markets_error")
                market_outcomes = []
            if market_outcomes:
                break
            wait_attempts += 1
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook waiting for markets (attempt {wait_attempts}/{max_wait_attempts})", flush=True)
            logger.info(
                "orderbook_waiting_for_markets",
                attempt=wait_attempts,
                max_attempts=max_wait_attempts,
                message="No open markets with clob_token_id yet; waiting for discovery",
            )
            await asyncio.sleep(30)

        while self.running and self.collector_status["orderbook"] == CollectorStatus.RUNNING:
            try:
                # Refresh market list each cycle
                market_outcomes = self._get_active_markets(limit=self.orderbook_limit)
                if not market_outcomes:
                    logger.warning("orderbook_no_markets", min_liquidity=self.min_liquidity_usd)
                    await asyncio.sleep(self.orderbook_interval)
                    continue

                snapshots_before = self.collector_stats["orderbook"].data_points_collected
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook cycle: {len(market_outcomes)} markets", flush=True)
                logger.info(
                    "orderbook_cycle_starting",
                    markets=len(market_outcomes),
                    limit="unlimited" if self.orderbook_limit == 0 else self.orderbook_limit,
                )

                # Collect orderbook for each (market_id, outcome_id, clob_token_id); CLOB API expects token id
                for market_id, _outcome_id, clob_token_id in market_outcomes:
                    if not self.running:
                        break

                    tid = str(clob_token_id).strip()
                    if not tid:
                        continue

                    try:
                        result = ingestion.ingest_snapshot(market_id, clob_token_id)
                        if result == "ok":
                            self.collector_stats["orderbook"].data_points_collected += 1
                    except Exception as e:
                        logger.debug("orderbook_snapshot_error", market_id=market_id, error=str(e))
                    await asyncio.sleep(0.07)

                snapshots_after = self.collector_stats["orderbook"].data_points_collected
                logger.info(
                    "orderbook_cycle_complete",
                    snapshots_total=snapshots_after,
                    snapshots_this_cycle=snapshots_after - snapshots_before,
                    markets_processed=len(market_outcomes),
                )
                if len(market_outcomes) > 0 and snapshots_after == snapshots_before:
                    logger.warning(
                        "orderbook_cycle_zero_snapshots",
                        markets=len(market_outcomes),
                        message="No snapshots saved this cycle; check CLOB API, circuit breaker, and token ids",
                    )

            except Exception as e:
                logger.error("orderbook_cycle_error", error=str(e))

            # Wait for next cycle
            await asyncio.sleep(self.orderbook_interval)

    async def _run_tiered_orderbook_collector(self) -> None:
        """Run orderbook collector with smart 3-tier collection strategy."""
        from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService

        ingestion = OrderbookIngestionService(self.database)

        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Tiered orderbook collector started", flush=True)
        logger.info(
            "tiered_orderbook_collector_started",
            tier1=f"{self.tiered_orderbook_config.tier1_limit} markets every {self.tiered_orderbook_config.tier1_interval_seconds}s",
            tier2=f"{self.tiered_orderbook_config.tier2_limit} markets every {self.tiered_orderbook_config.tier2_interval_seconds}s",
            tier3=f"signal markets every {self.tiered_orderbook_config.tier3_interval_seconds}s" if self.tiered_orderbook_config.tier3_enabled else "disabled",
        )

        # Main collection loop
        loop_count = 0
        while self.running and self.collector_status["orderbook"] == CollectorStatus.RUNNING:
            loop_count += 1
            now = datetime.now(timezone.utc)

            # Debug: Print loop iteration every 30 seconds
            if loop_count % 3 == 1:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Orderbook loop iteration {loop_count}", flush=True)

            # Tier 1: Top liquidity markets (collect frequently)
            should_run_tier1 = self._should_run_tier("tier1", now, self.tiered_orderbook_config.tier1_interval_seconds)
            if loop_count == 1:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Tier1 should_run: {should_run_tier1} (interval: {self.tiered_orderbook_config.tier1_interval_seconds}s)", flush=True)
            if should_run_tier1:
                await self._collect_tier("tier1", self._get_tier1_markets, ingestion)

            # Tier 2: Medium liquidity markets (collect less frequently)
            should_run_tier2 = self._should_run_tier("tier2", now, self.tiered_orderbook_config.tier2_interval_seconds)
            if loop_count == 1:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Tier2 should_run: {should_run_tier2} (interval: {self.tiered_orderbook_config.tier2_interval_seconds}s)", flush=True)
            if should_run_tier2:
                await self._collect_tier("tier2", self._get_tier2_markets, ingestion)

            # Tier 3: Signal-generating markets (collect to support active trades)
            if self.tiered_orderbook_config.tier3_enabled:
                should_run_tier3 = self._should_run_tier("tier3", now, self.tiered_orderbook_config.tier3_interval_seconds)
                if loop_count == 1:
                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Tier3 should_run: {should_run_tier3} (interval: {self.tiered_orderbook_config.tier3_interval_seconds}s)", flush=True)
                if should_run_tier3:
                    await self._collect_tier("tier3", self._get_tier3_markets, ingestion)

            # Sleep before next check (short interval to ensure timely tier execution)
            await asyncio.sleep(10)

    def _should_run_tier(self, tier_name: str, now: datetime, interval_seconds: int) -> bool:
        """Check if a tier should run based on its interval."""
        last_run = self.tier_last_run.get(tier_name)
        if last_run is None:
            return True  # First run
        elapsed = (now - last_run).total_seconds()
        return elapsed >= interval_seconds

    async def _collect_tier(
        self,
        tier_name: str,
        get_markets_func: Callable[[], list[tuple[str, str, str]]],
        ingestion,
    ) -> None:
        """Collect orderbook snapshots for a specific tier."""
        try:
            # Get markets for this tier
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {tier_name.upper()}: Querying for markets...", flush=True)
            market_outcomes = get_markets_func()
            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {tier_name.upper()}: Query returned {len(market_outcomes)} markets", flush=True)

            if not market_outcomes:
                logger.debug(f"{tier_name}_no_markets")
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {tier_name.upper()}: No markets found, skipping collection", flush=True)
                self.tier_last_run[tier_name] = datetime.now(timezone.utc)
                return

            print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {tier_name.upper()}: collecting {len(market_outcomes)} markets", flush=True)
            logger.info(
                f"{tier_name}_collection_starting",
                markets=len(market_outcomes),
            )

            snapshots_before = self.tier_stats[tier_name]["snapshots_collected"]
            self.tier_stats[tier_name]["markets_attempted"] = len(market_outcomes)

            # Collect orderbook for each market
            for market_id, _outcome_id, clob_token_id in market_outcomes:
                if not self.running:
                    break

                tid = str(clob_token_id).strip()
                if not tid:
                    continue

                try:
                    result = ingestion.ingest_snapshot(market_id, clob_token_id)
                    if result == "ok":
                        self.collector_stats["orderbook"].data_points_collected += 1
                        self.tier_stats[tier_name]["snapshots_collected"] += 1
                except Exception as e:
                    logger.debug(f"{tier_name}_snapshot_error", market_id=market_id, error=str(e))

                await asyncio.sleep(0.07)  # Rate limiting

            snapshots_collected = self.tier_stats[tier_name]["snapshots_collected"] - snapshots_before
            success_rate = (snapshots_collected / len(market_outcomes) * 100) if market_outcomes else 0

            self.tier_last_run[tier_name] = datetime.now(timezone.utc)
            self.tier_stats[tier_name]["last_run"] = datetime.now(timezone.utc)

            logger.info(
                f"{tier_name}_collection_complete",
                markets_attempted=len(market_outcomes),
                snapshots_collected=snapshots_collected,
                success_rate_pct=round(success_rate, 1),
                total_snapshots=self.tier_stats[tier_name]["snapshots_collected"],
            )

            print(
                f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] {tier_name.upper()}: "
                f"{snapshots_collected}/{len(market_outcomes)} snapshots ({success_rate:.1f}% success rate)",
                flush=True,
            )

        except Exception as e:
            logger.error(f"{tier_name}_collection_error", error=str(e), exc_info=True)

    async def _run_market_discovery(self) -> None:
        """Run periodic market discovery with sync trigger."""
        from polytrader.data.ingestion import MarketDiscoveryService

        self.collector_status["market_discovery"] = CollectorStatus.RUNNING

        logger.info("market_discovery_initializing")
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: initializing service...", flush=True)

        discovery = MarketDiscoveryService(database=self.database)

        logger.info("market_discovery_service_ready")
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: service ready, entering loop...", flush=True)

        # Debug: Check loop condition
        logger.info(
            "market_discovery_loop_condition",
            running=self.running,
            status=self.collector_status["market_discovery"],
            interval_minutes=self.market_discovery_interval,
        )
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: Loop check - running={self.running}, status={self.collector_status['market_discovery']}, interval={self.market_discovery_interval} min", flush=True)

        while self.running and self.collector_status["market_discovery"] == CollectorStatus.RUNNING:
            try:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: ENTERED LOOP - starting discovery cycle", flush=True)
                logger.info("market_discovery_starting")

                # Discover new markets (returns count of new markets found)
                # discover_markets is sync; run in thread to avoid blocking and "await int" error
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: Calling discover_markets() with incremental=True, limit=500, max_markets=None", flush=True)

                # Configurable via MARKET_DISCOVERY_TIMEOUT_SECONDS env var (default 1800s / 30 min).
                # Polymarket now has 50k+ markets; 600s was too tight. 1800s accommodates ~54k markets
                # at ~18k/300s and leaves headroom for Gamma API slowdowns.
                _discovery_timeout = float(os.environ.get("MARKET_DISCOVERY_TIMEOUT_SECONDS", "1800"))
                try:
                    # Full discovery mode: Discover ALL markets using pagination
                    # Gamma API is slow (~60s per 500 markets); 1800s allows ~54k markets per cycle
                    new_count = await asyncio.wait_for(
                        asyncio.to_thread(
                            discovery.discover_markets,
                            status="open",  # Focus on open markets
                            incremental=True,  # Use pagination to efficiently skip existing markets
                            limit=500,  # Fetch 500 markets per API call
                            max_markets=None,  # No limit - discover ALL markets
                        ),
                        timeout=_discovery_timeout
                    )
                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: discover_markets() returned: {new_count}", flush=True)
                except asyncio.TimeoutError:
                    logger.error("market_discovery_timeout", timeout_seconds=_discovery_timeout)
                    print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: TIMEOUT after {_discovery_timeout:.0f}s - skipping this cycle", flush=True)
                    new_count = 0

                self.collector_stats["market_discovery"].data_points_collected += 1
                
                logger.info(
                    "market_discovery_complete",
                    new_markets=new_count if isinstance(new_count, int) else 0,
                )
                
                # Trigger subscription refresh if new markets were found
                if new_count and new_count > 0:
                    logger.info("triggering_subscription_refresh", new_markets=new_count)
                    self._refresh_subscriptions_event.set()
                    # Clear the event after a short delay to allow collectors to see it
                    await asyncio.sleep(1)
                    self._refresh_subscriptions_event.clear()

            except Exception as e:
                logger.error("market_discovery_error", error=str(e), exc_info=True)
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery ERROR: {e}", flush=True)

            # Wait for next discovery
            await asyncio.sleep(self.market_discovery_interval * 60)

        # If we exit the loop, log why
        logger.info(
            "market_discovery_loop_exited",
            running=self.running,
            status=self.collector_status["market_discovery"],
        )
        print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Market Discovery: Loop EXITED - running={self.running}, status={self.collector_status['market_discovery']}", flush=True)

    async def _health_monitor(self) -> None:
        """Monitor health of all collectors."""
        while self.running:
            await asyncio.sleep(60)

            status_line = []
            for name, config in self.collectors.items():
                if not config.enabled:
                    continue

                status = self.collector_status[name]
                stats = self.collector_stats[name]
                emoji = {
                    CollectorStatus.RUNNING: "✓",
                    CollectorStatus.STOPPED: "○",
                    CollectorStatus.FAILED: "✗",
                    CollectorStatus.RESTARTING: "↻",
                    CollectorStatus.STARTING: "…",
                }[status]

                status_line.append(f"{emoji} {name}({stats.data_points_collected})")

            if status_line:
                print(f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] Health: {' | '.join(status_line)}", flush=True)

    def _print_final_stats(self) -> None:
        """Print final statistics."""
        print()
        print("=" * 80)
        print("COLLECTION SUMMARY")
        print("=" * 80)

        for name, config in self.collectors.items():
            if not config.enabled:
                continue

            stats = self.collector_stats[name]
            print(f"\n{config.name}:")
            print(f"  Start count: {stats.start_count}")
            print(f"  Restart count: {stats.restart_count}")
            print(f"  Data points: {stats.data_points_collected}")
            if stats.last_error:
                print(f"  Last error: {stats.last_error}")

        print()
        print("=" * 80)


async def main():
    """Main entry point."""
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Unified data collection service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Start all collectors with NO LIMITS (recommended for production)
  python scripts/core/start/start_unified_collection.py --all

  # Start all collectors
  python scripts/core/start/start_unified_collection.py

  # Start specific collectors
  python scripts/core/start/start_unified_collection.py --collectors ohlcv,orderbook

  # Custom limits (use --all for no limits)
  python scripts/core/start/start_unified_collection.py --ohlcv-limit 100 --orderbook-limit 50

  # Custom liquidity threshold
  python scripts/core/start/start_unified_collection.py --all --min-liquidity 1000

  # Dry run
  python scripts/core/start/start_unified_collection.py --dry-run
        """,
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="Collect for ALL active markets (no limits). Do NOT use in production; use capped --ohlcv-limit/orderbook limits. See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md.",
    )
    parser.add_argument(
        "--collectors",
        type=str,
        default="ohlcv,orderbook,market_discovery",
        help="Comma-separated list of collectors to run (default: all)",
    )
    parser.add_argument(
        "--ohlcv-limit",
        type=int,
        default=0,
        help="Max markets for OHLCV collection (0 = no limit, default: 0)",
    )
    parser.add_argument(
        "--ohlcv-interval",
        type=int,
        default=5,
        help="OHLCV bar interval in minutes (default: 5)",
    )
    parser.add_argument(
        "--orderbook-limit",
        type=int,
        default=0,
        help="Max markets for orderbook collection (0 = no limit, default: 0)",
    )
    parser.add_argument(
        "--orderbook-interval",
        type=int,
        default=300,
        help="Orderbook snapshot interval in seconds (default: 300)",
    )
    parser.add_argument(
        "--discovery-interval",
        type=int,
        default=15,
        help="Market discovery interval in minutes (default: 15)",
    )
    parser.add_argument(
        "--min-liquidity",
        type=float,
        default=500,
        help="Minimum liquidity (USD) for a market to be collected (default: 500)",
    )
    parser.add_argument(
        "--min-volume",
        type=float,
        default=0,
        help="Minimum 24h volume for a market to be collected (default: 0)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be started without starting",
    )

    # Tiered orderbook collection arguments
    parser.add_argument(
        "--orderbook-tiered",
        action="store_true",
        help="Enable tiered orderbook collection (smart 3-tier strategy)",
    )
    parser.add_argument(
        "--orderbook-tier1-limit",
        type=int,
        default=200,
        help="Tier 1: Number of top markets by volume (default: 200)",
    )
    parser.add_argument(
        "--orderbook-tier1-interval",
        type=int,
        default=300,
        help="Tier 1: Collection interval in seconds (default: 300)",
    )
    parser.add_argument(
        "--orderbook-tier2-limit",
        type=int,
        default=300,
        help="Tier 2: Number of medium markets by volume (default: 300)",
    )
    parser.add_argument(
        "--orderbook-tier2-interval",
        type=int,
        default=900,
        help="Tier 2: Collection interval in seconds (default: 900)",
    )
    parser.add_argument(
        "--orderbook-tier3-enabled",
        action="store_true",
        default=True,
        help="Tier 3: Enable signal-generating markets collection (default: enabled)",
    )
    parser.add_argument(
        "--orderbook-tier3-interval",
        type=int,
        default=600,
        help="Tier 3: Collection interval in seconds (default: 600)",
    )

    # REST OHLCV polling arguments
    parser.add_argument(
        "--rest-ohlcv-limit",
        type=int,
        default=0,
        help="Max markets for REST OHLCV polling tier (0 = disabled, default: 0)",
    )
    parser.add_argument(
        "--rest-ohlcv-interval",
        type=int,
        default=30,
        help="REST OHLCV polling cycle interval in minutes (default: 30)",
    )
    parser.add_argument(
        "--rest-ohlcv-rate",
        type=float,
        default=5.0,
        help="REST OHLCV max requests per second (default: 5.0)",
    )

    args = parser.parse_args()

    # Parse collectors
    enabled_collectors = [c.strip().lower() for c in args.collectors.split(",")]

    # Handle --all flag (no limits)
    ohlcv_limit = 0 if args.all else args.ohlcv_limit
    orderbook_limit = 0 if args.all else args.orderbook_limit
    if ohlcv_limit == 0 or orderbook_limit == 0:
        print(
            "WARNING: Unlimited OHLCV/orderbook limits can cause WebSocket keepalive timeouts, "
            "stale subscriptions, and CLOB rate limits. Use capped limits in production. "
            "See docs/OHLCV_ORDERBOOK_ZERO_ROOT_CAUSE.md"
        )

    # Create tiered orderbook config if enabled
    tiered_config = None
    if args.orderbook_tiered:
        tiered_config = TieredOrderbookConfig(
            enabled=True,
            tier1_limit=args.orderbook_tier1_limit,
            tier1_interval_seconds=args.orderbook_tier1_interval,
            tier2_limit=args.orderbook_tier2_limit,
            tier2_interval_seconds=args.orderbook_tier2_interval,
            tier3_enabled=args.orderbook_tier3_enabled,
            tier3_interval_seconds=args.orderbook_tier3_interval,
            total_limit=500,  # Safety cap
        )

    if args.dry_run:
        print("DRY RUN - Would start:")
        for c in enabled_collectors:
            print(f"  - {c}")
        print(f"\nConfiguration:")
        print(f"  OHLCV limit: {'unlimited' if ohlcv_limit == 0 else ohlcv_limit}")
        if args.orderbook_tiered:
            print(f"  Orderbook: TIERED mode")
            print(f"    Tier 1: {args.orderbook_tier1_limit} markets every {args.orderbook_tier1_interval}s")
            print(f"    Tier 2: {args.orderbook_tier2_limit} markets every {args.orderbook_tier2_interval}s")
            print(f"    Tier 3: {'enabled' if args.orderbook_tier3_enabled else 'disabled'} every {args.orderbook_tier3_interval}s")
        else:
            print(f"  Orderbook limit: {'unlimited' if orderbook_limit == 0 else orderbook_limit}")
        print(f"  Min liquidity: ${args.min_liquidity:,.0f}")
        print(f"  Min volume: ${args.min_volume:,.0f}")
        return 0

    # Create service
    service = UnifiedCollectionService(
        ohlcv_enabled="ohlcv" in enabled_collectors,
        orderbook_enabled="orderbook" in enabled_collectors,
        market_discovery_enabled="market_discovery" in enabled_collectors,
        ohlcv_limit=ohlcv_limit,
        ohlcv_interval_minutes=args.ohlcv_interval,
        orderbook_limit=orderbook_limit,
        orderbook_interval_seconds=args.orderbook_interval,
        market_discovery_interval_minutes=args.discovery_interval,
        min_liquidity_usd=args.min_liquidity,
        min_volume_24h=args.min_volume,
        tiered_orderbook_config=tiered_config,
        rest_ohlcv_limit=args.rest_ohlcv_limit,
        rest_ohlcv_interval_minutes=args.rest_ohlcv_interval,
        rest_ohlcv_rate=args.rest_ohlcv_rate,
    )

    # Start health server for monitoring
    # Railway exposes services via $PORT - use it if available, otherwise 8001
    from polytrader.data.ingestion.health_server import run_health_server
    import os

    health_port = int(os.getenv("PORT", os.getenv("HEALTH_PORT", "8001")))
    health_server = None

    try:
        health_server = await run_health_server(port=health_port)
        logger.info(
            "data_collection_health_server_started",
            port=health_port,
            endpoints=["/health", "/health/websocket", "/health/live"],
            message=f"Health endpoints accessible at http://localhost:{health_port}/health",
        )
    except Exception as e:
        logger.warning(
            "health_server_start_failed_continuing_without_health_endpoint",
            error=str(e),
            port=health_port,
        )

    # Handle shutdown signals
    loop = asyncio.get_event_loop()

    def shutdown_handler(sig):
        print(f"\nReceived {sig.name}, shutting down...")
        asyncio.create_task(service.stop())
        if health_server:
            asyncio.create_task(health_server.stop())

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, lambda s=sig: shutdown_handler(s))

    # Start service
    try:
        await service.start()
    except KeyboardInterrupt:
        pass
    finally:
        await service.stop()
        if health_server:
            await health_server.stop()

    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
