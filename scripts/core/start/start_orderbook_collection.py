#!/usr/bin/env python3
"""
Start Orderbook Collection Service

Collects orderbook snapshots at regular intervals to build microstructure history.
This complements the existing OHLCV data (190K+ bars) with detailed orderbook dynamics.

Ensure markets/outcomes are populated (e.g. run discovery) before starting; otherwise
outcome_not_in_db failures will be high.

Three collection modes:
1. FULL: Intelligence service (orderbook + OHLCV + trades + metrics)
2. STREAMING: WebSocket-based real-time orderbook streaming  
3. SNAPSHOT: Periodic polling-based snapshot collection (recommended for start)

Usage:
    # Start snapshot collection (recommended)
    python scripts/start_orderbook_collection.py --mode snapshot --interval 300
    
    # Start streaming (WebSocket-based)
    python scripts/start_orderbook_collection.py --mode streaming
    
    # Start full intelligence service
    python scripts/start_orderbook_collection.py --mode full
    
    # Limit to top N markets by liquidity
    python scripts/start_orderbook_collection.py --mode snapshot --limit 50
    
    # Dry run to see what would be collected
    python scripts/start_orderbook_collection.py --mode snapshot --dry-run
"""

import argparse
import asyncio
import json
import sys
from collections import deque
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.config import get_settings
from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.ingestion.orderbook_ingestion import OrderbookIngestionService
from polytrader.data.ingestion.orderbook_streaming import OrderbookStreamingService
from polytrader.data.intelligence.orchestrator import IntelligenceOrchestrator
from polytrader.data.storage import (
    Database,
    MarketRepository,
    OutcomeRepository,
    OrderbookSnapshotRepository,
    get_database,
)
from polytrader.orchestration.events import EventBus
from sqlalchemy import text

logger = get_logger(__name__)


class OrderbookCollectionService:
    """Manages orderbook snapshot collection."""

    def __init__(
        self,
        mode: str = "snapshot",
        interval_seconds: int = 300,
        limit: int = 100,
        dry_run: bool = False,
    ):
        """Initialize collection service.

        Args:
            mode: Collection mode (snapshot/streaming/full).
            interval_seconds: Seconds between snapshots (snapshot mode only).
            limit: Maximum number of markets to track.
            dry_run: If True, show what would be collected without collecting.
        """
        self.mode = mode
        self.interval = interval_seconds
        self.limit = limit
        self.dry_run = dry_run

        self.database = get_database()
        self.settings = get_settings()
        self.running = False

        # Skip tokens that returned orderbook_404 in the last N cycles (reduces 404s)
        self.skip_404_cycles = 3
        self.recent_404_pairs: deque[set[tuple[str, str]]] = deque(maxlen=self.skip_404_cycles)

        # Statistics
        self.stats = {
            "markets_tracked": 0,
            "snapshots_collected": 0,
            "snapshots_failed": 0,
            "start_time": None,
        }

        logger.info(
            "orderbook_collection_initialized",
            mode=mode,
            interval=interval_seconds,
            limit=limit,
            dry_run=dry_run,
        )

    async def start(self) -> None:
        """Start collection service based on mode."""
        self.stats["start_time"] = datetime.now(timezone.utc)
        self.running = True

        print("=" * 80)
        print("ORDERBOOK COLLECTION SERVICE")
        print("=" * 80)
        print(f"Mode: {self.mode}")
        print(f"Interval: {self.interval} seconds")
        print(f"Market Limit: {self.limit}")
        print(f"Dry Run: {self.dry_run}")
        print("=" * 80)
        print()

        if self.mode == "snapshot":
            await self._run_snapshot_mode()
        elif self.mode == "streaming":
            await self._run_streaming_mode()
        elif self.mode == "full":
            await self._run_full_intelligence_mode()
        else:
            print(f"Error: Unknown mode '{self.mode}'")
            print("Valid modes: snapshot, streaming, full")
            sys.exit(1)

    async def _run_snapshot_mode(self):
        """Run periodic snapshot collection (polling-based)."""
        print("📸 SNAPSHOT MODE (Polling-based)")
        print("-" * 80)
        print("Collecting orderbook snapshots at regular intervals")
        print("This is the simplest and most reliable method")
        print()

        # Get markets to track
        markets = await self._get_markets_to_track()

        if not markets:
            print("❌ No markets found to track")
            return

        self.stats["markets_tracked"] = len(markets)

        print(f"✓ Tracking {len(markets)} markets")
        print()

        if self.dry_run:
            print("DRY RUN - Would collect from:")
            for i, (market_id, market_question, outcomes) in enumerate(markets[:10], 1):
                print(f"  {i}. {market_question[:60]}...")
                print(f"     Market ID: {market_id}")
                print(f"     Outcomes: {len(outcomes)}")
            if len(markets) > 10:
                print(f"  ... and {len(markets) - 10} more markets")
            return

        print("Starting collection loop...")
        logger.info(
            "orderbook_collection_starting",
            message="Ensure markets/outcomes are populated (e.g. run discovery) to avoid outcome_not_in_db failures",
        )
        print(f"Next snapshot: {datetime.now(timezone.utc) + timedelta(seconds=self.interval)}")
        print("Press Ctrl+C to stop gracefully")
        print()

        # Initialize ingestion service
        ingestion = OrderbookIngestionService(self.database)

        cycle = 0
        try:
            while self.running:
                cycle += 1
                cycle_start = datetime.now(timezone.utc)

                print(f"[Cycle {cycle}] Starting collection...")

                skip_set = set().union(*self.recent_404_pairs) if self.recent_404_pairs else set()
                try:
                    with self.database.session() as session:
                        rows = session.execute(
                            text("SELECT market_id, clob_token_id FROM orderbook_skip_list")
                        ).fetchall()
                        for row in rows:
                            skip_set.add((row.market_id, row.clob_token_id))
                except Exception as e:
                    err = str(e).lower()
                    if "orderbook_skip_list" in err and ("does not exist" in err or "relation" in err):
                        logger.info(
                            "orderbook_skip_list_missing",
                            message="Table orderbook_skip_list does not exist; run migration 075_add_orderbook_skip_list.sql",
                        )
                    else:
                        logger.debug("orderbook_skip_list_load", error=str(e))
                # Pick up coverage requests from trading loop (markets outside top-200).
                # Trading loop writes markets it wants to trade but lack orderbook data.
                # We append them to this cycle's market list so they get collected immediately.
                try:
                    with self.database.session() as session:
                        requested_rows = session.execute(
                            text("""
                                SELECT market_id, outcome_ids FROM orderbook_coverage_requests
                                WHERE requested_at > NOW() - INTERVAL '24 hours'
                            """)
                        ).fetchall()
                        existing_ids = {mid for mid, _, _ in markets}
                        added = 0
                        for row in requested_rows:
                            if row.market_id not in existing_ids:
                                oids = json.loads(row.outcome_ids) if isinstance(row.outcome_ids, str) else row.outcome_ids
                                markets.append((row.market_id, "[coverage-request]", oids))
                                existing_ids.add(row.market_id)
                                added += 1
                        if added:
                            print(f"[Cycle {cycle}] +{added} coverage-requested markets")
                        # TTL cleanup: remove stale requests (>24h)
                        session.execute(text("""
                            DELETE FROM orderbook_coverage_requests
                            WHERE requested_at < NOW() - INTERVAL '24 hours'
                        """))
                        session.commit()
                except Exception as e:
                    err_str = str(e).lower()
                    if "orderbook_coverage_requests" in err_str and ("does not exist" in err_str or "relation" in err_str):
                        pass  # Migration not yet applied — safe to ignore
                    else:
                        logger.warning("coverage_request_read_failed", error=str(e))

                cycle_404_pairs: set[tuple[str, str]] = set()

                cycle_success = 0
                cycle_failed = 0
                cycle_skipped = 0
                failed_pairs: list[tuple[str, str]] = []
                fail_reasons: dict[str, int] = {
                    "outcome_not_in_db": 0,
                    "orderbook_404": 0,
                    "error": 0,
                }

                for market_id, market_question, outcomes in markets:
                    for outcome_id in outcomes:
                        if (market_id, outcome_id) in skip_set:
                            cycle_skipped += 1
                            continue
                        try:
                            result = ingestion.ingest_snapshot(market_id, outcome_id)
                            if result == "ok":
                                cycle_success += 1
                                self.stats["snapshots_collected"] += 1
                            else:
                                cycle_failed += 1
                                self.stats["snapshots_failed"] += 1
                                failed_pairs.append((market_id, outcome_id))
                                if result in fail_reasons:
                                    fail_reasons[result] += 1
                                if result == "orderbook_404":
                                    cycle_404_pairs.add((market_id, outcome_id))
                        except Exception as e:
                            cycle_failed += 1
                            self.stats["snapshots_failed"] += 1
                            failed_pairs.append((market_id, outcome_id))
                            fail_reasons["error"] += 1
                            logger.error(
                                "snapshot_collection_error",
                                market_id=market_id,
                                outcome_id=outcome_id,
                                error=str(e),
                            )
                        await asyncio.sleep(0.07)  # Stay under CLOB rate limit (~14 req/s)

                self.recent_404_pairs.append(cycle_404_pairs)

                if cycle_404_pairs:
                    try:
                        with self.database.session() as session:
                            for market_id, clob_token_id in cycle_404_pairs:
                                session.execute(
                                    text(
                                        """
                                        INSERT INTO orderbook_skip_list (market_id, clob_token_id, reason)
                                        VALUES (:market_id, :clob_token_id, 'orderbook_404')
                                        ON CONFLICT (market_id, clob_token_id) DO NOTHING
                                        """
                                    ),
                                    {"market_id": market_id, "clob_token_id": clob_token_id},
                                )
                            session.commit()
                    except Exception as e:
                        err = str(e).lower()
                        if "orderbook_skip_list" in err and ("does not exist" in err or "relation" in err):
                            logger.info(
                                "orderbook_skip_list_missing",
                                message="Table orderbook_skip_list does not exist; run migration 075_add_orderbook_skip_list.sql",
                            )
                        else:
                            logger.debug("orderbook_skip_list_insert", error=str(e))

                cycle_duration = (datetime.now(timezone.utc) - cycle_start).total_seconds()

                if failed_pairs:
                    sample_size = min(10, len(failed_pairs))
                    sample = [
                        {"market_id": m, "outcome_id": o[:32] + "..." if len(str(o)) > 32 else o}
                        for m, o in failed_pairs[:sample_size]
                    ]
                    logger.info(
                        "orderbook_cycle_failures",
                        cycle=cycle,
                        failed_count=cycle_failed,
                        outcome_not_in_db=fail_reasons["outcome_not_in_db"],
                        orderbook_404=fail_reasons["orderbook_404"],
                        error=fail_reasons["error"],
                        sample=sample,
                        sample_size=sample_size,
                    )

                skip_msg = f" | Skipped: {cycle_skipped}" if cycle_skipped else ""
                print(
                    f"[Cycle {cycle}] Collected: {cycle_success} | "
                    f"Failed: {cycle_failed} | "
                    f"Duration: {cycle_duration:.1f}s{skip_msg}"
                )

                # Display stats
                self._display_stats()

                # Wait for next interval
                next_cycle = datetime.now(timezone.utc) + timedelta(seconds=self.interval)
                print(f"Next collection: {next_cycle.strftime('%H:%M:%S')}")
                print()

                await asyncio.sleep(self.interval)

        except KeyboardInterrupt:
            print("\n\n⏹️  Collection stopped by user")
            self.running = False
        except Exception as e:
            print(f"\n\n❌ Collection error: {e}")
            logger.error("collection_loop_error", error=str(e), exc_info=True)
        finally:
            self._display_final_stats()

    async def _run_streaming_mode(self):
        """Run WebSocket-based orderbook streaming."""
        print("📡 STREAMING MODE (WebSocket-based)")
        print("-" * 80)
        print("Real-time orderbook updates via WebSocket")
        print("High-frequency data collection with live updates")
        print()

        # Get markets to track
        markets = await self._get_markets_to_track()

        if not markets:
            print("❌ No markets found to track")
            return

        self.stats["markets_tracked"] = len(markets)

        print(f"✓ Tracking {len(markets)} markets")
        print()

        if self.dry_run:
            print("DRY RUN - Would stream from:")
            for i, (market_id, market_question, outcomes) in enumerate(markets[:10], 1):
                print(f"  {i}. {market_question[:60]}...")
            if len(markets) > 10:
                print(f"  ... and {len(markets) - 10} more markets")
            return

        # Initialize streaming service
        streaming = OrderbookStreamingService(
            database=self.database,
            max_snapshot_history=self.settings.orderbook_max_snapshot_history,
        )

        # Subscribe to all markets
        print("Subscribing to markets...")
        for market_id, _, outcomes in markets:
            for outcome_id in outcomes:
                streaming.subscribe_orderbook(market_id, outcome_id)
        print(f"✓ Subscribed to {len(streaming.subscribed_markets)} market/outcome pairs")
        print()

        # Register snapshot handler
        def on_snapshot(snapshot):
            self.stats["snapshots_collected"] += 1
            if self.stats["snapshots_collected"] % 100 == 0:
                print(
                    f"[{datetime.now(timezone.utc).strftime('%H:%M:%S')}] "
                    f"Collected {self.stats['snapshots_collected']} snapshots"
                )

        streaming.register_orderbook_handler(on_snapshot)

        # Start streaming
        try:
            print("Starting WebSocket streaming...")
            await streaming.start()
            print("✓ Streaming active")
            print()
            print("Listening for orderbook updates...")
            print("Press Ctrl+C to stop")
            print()

            # Keep running
            while self.running:
                await asyncio.sleep(10)
                self._display_stats()

        except KeyboardInterrupt:
            print("\n\n⏹️  Streaming stopped by user")
            self.running = False
        except Exception as e:
            print(f"\n\n❌ Streaming error: {e}")
            logger.error("streaming_error", error=str(e), exc_info=True)
        finally:
            await streaming.stop()
            self._display_final_stats()

    async def _run_full_intelligence_mode(self):
        """Run full intelligence orchestrator (orderbook + OHLCV + trades + metrics)."""
        print("🧠 FULL INTELLIGENCE MODE")
        print("-" * 80)
        print("Comprehensive data collection:")
        print("  - Orderbook snapshots")
        print("  - OHLCV bars")
        print("  - Trade data")
        print("  - Market metrics")
        print("  - Quality analysis")
        print()

        if self.dry_run:
            print("DRY RUN - Would start intelligence orchestrator")
            print("This would collect all market data types")
            return

        # Initialize intelligence orchestrator
        event_bus = EventBus()
        orchestrator = IntelligenceOrchestrator(
            database=self.database,
            event_bus=event_bus,
        )

        try:
            print("Starting intelligence orchestrator...")
            await orchestrator.start()
            print("✓ Intelligence service running")
            print()
            print("Collecting comprehensive market data...")
            print("Press Ctrl+C to stop")
            print()

            # Keep running
            while self.running:
                await asyncio.sleep(60)
                # Could display intelligence stats here

        except KeyboardInterrupt:
            print("\n\n⏹️  Intelligence service stopped by user")
            self.running = False
        except Exception as e:
            print(f"\n\n❌ Intelligence service error: {e}")
            logger.error("intelligence_error", error=str(e), exc_info=True)
        finally:
            await orchestrator.stop()
            print("✓ Intelligence service stopped")

    async def _get_markets_to_track(self) -> list[tuple[str, str, list[str]]]:
        """Get list of markets to track with their outcomes.

        Returns:
            List of (market_id, market_question, [outcome_ids]) tuples.
        """
        print("Discovering markets to track...")

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            # Get open markets sorted by liquidity
            markets = market_repo.list_open(limit=self.limit * 2)

            # Filter for active markets only (not yet ended) — avoids orderbook 404s for resolved markets
            now = datetime.now(timezone.utc)
            current_markets = []
            for market in markets:
                end_date = market.end_date.replace(tzinfo=timezone.utc) if market.end_date is not None and market.end_date.tzinfo is None else market.end_date
                if end_date is not None and end_date <= now:
                    continue  # Skip ended/resolved markets

                # Get outcomes
                outcomes = outcome_repo.get_by_market(market.id)
                if not outcomes:
                    continue

                # Get CLOB token IDs (filter out outcomes without token IDs)
                outcome_ids = [o.clob_token_id for o in outcomes if o.clob_token_id]
                if not outcome_ids:
                    continue  # Skip markets with no valid outcomes

                current_markets.append((market.id, market.question, outcome_ids))

                if len(current_markets) >= self.limit:
                    break

        print(f"✓ Found {len(current_markets)} markets")
        return current_markets

    def _display_stats(self):
        """Display current collection statistics."""
        if not self.stats["start_time"]:
            return

        uptime = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
        rate = self.stats["snapshots_collected"] / uptime if uptime > 0 else 0

        print(
            f"📊 Stats: {self.stats['snapshots_collected']} collected | "
            f"{self.stats['snapshots_failed']} failed | "
            f"{rate:.2f} snapshots/sec | "
            f"Uptime: {int(uptime)}s"
        )

    def _display_final_stats(self):
        """Display final collection statistics."""
        print()
        print("=" * 80)
        print("COLLECTION SUMMARY")
        print("=" * 80)

        if not self.stats["start_time"]:
            return

        uptime = (datetime.now(timezone.utc) - self.stats["start_time"]).total_seconds()
        rate = self.stats["snapshots_collected"] / uptime if uptime > 0 else 0

        print(f"Markets Tracked: {self.stats['markets_tracked']}")
        print(f"Snapshots Collected: {self.stats['snapshots_collected']}")
        print(f"Snapshots Failed: {self.stats['snapshots_failed']}")
        print(f"Collection Rate: {rate:.2f} snapshots/sec")
        print(f"Total Duration: {int(uptime)} seconds ({uptime / 3600:.1f} hours)")
        print("=" * 80)

        # Query final database stats
        try:
            with self.database.session() as session:
                result = session.execute(
                    text(
                        """
                    SELECT 
                        COUNT(*) as total,
                        COUNT(DISTINCT market_id) as markets,
                        MIN(timestamp) as earliest,
                        MAX(timestamp) as latest
                    FROM orderbook_snapshots
                """
                    )
                )
                row = result.fetchone()

                print()
                print("DATABASE STATUS:")
                print(f"Total snapshots: {row.total:,}")
                print(f"Unique markets: {row.markets:,}")
                if row.earliest and row.latest:
                    print(f"Time range: {row.earliest} to {row.latest}")
                print("=" * 80)
        except Exception as e:
            logger.error("stats_query_error", error=str(e))


async def main():
    """Main entry point."""
    setup_logging()

    parser = argparse.ArgumentParser(
        description="Start orderbook collection service",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Collection Modes:
  snapshot   - Periodic polling (simple, reliable, recommended)
  streaming  - WebSocket real-time (high-frequency, complex)
  full       - Full intelligence service (all data types)

Examples:
  # Start snapshot collection (5min intervals, top 50 markets)
  python scripts/start_orderbook_collection.py --mode snapshot --interval 300 --limit 50
  
  # Start streaming (WebSocket-based)
  python scripts/start_orderbook_collection.py --mode streaming --limit 100
  
  # Start full intelligence service
  python scripts/start_orderbook_collection.py --mode full
  
  # Dry run to preview
  python scripts/start_orderbook_collection.py --mode snapshot --dry-run

Recommendations:
  - Start with 'snapshot' mode for simplicity
  - Use 300s (5min) interval to match OHLCV data
  - Track 50-100 markets initially
  - Monitor for 1 hour to verify it works
  - Scale up once stable
        """,
    )

    parser.add_argument(
        "--mode",
        choices=["snapshot", "streaming", "full"],
        default="snapshot",
        help="Collection mode (default: snapshot)",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=300,
        help="Snapshot interval in seconds (snapshot mode only, default: 300)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of markets to track (default: 100)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be collected without collecting",
    )

    args = parser.parse_args()

    # Create and start service
    service = OrderbookCollectionService(
        mode=args.mode,
        interval_seconds=args.interval,
        limit=args.limit,
        dry_run=args.dry_run,
    )

    await service.start()

    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        sys.exit(1)
