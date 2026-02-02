#!/usr/bin/env python3
"""
Backfill OHLCV data from Data-API trades for resolved markets.

This script fetches historical trades from the Polymarket Data-API
and builds OHLCV bars for resolved markets that lack price history.

Key features:
- Uses public Data-API /trades endpoint (no auth required)
- Uses bulk_create_or_update() for safe upserts (no duplicates)
- Can run in parallel with other processes due to upsert pattern
- Resumable with progress tracking

Usage:
    # Test with 10 markets
    python scripts/backfill_trades_to_ohlcv.py --test --limit 10

    # Full backfill
    python scripts/backfill_trades_to_ohlcv.py --all --timeframe 1h

    # Resume from failure
    python scripts/backfill_trades_to_ohlcv.py --resume
"""

import argparse
import asyncio
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
import structlog

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.core.config import get_settings
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.storage.database import Database
from polytrader.data.storage.repositories import OHLCVBarRepository

logger = structlog.get_logger(__name__)

# Data-API endpoint (public, no auth required)
DATA_API_BASE = "https://data-api.polymarket.com"
TRADES_ENDPOINT = f"{DATA_API_BASE}/trades"

# Rate limiting
RATE_LIMIT_DELAY = 0.3  # seconds between API calls
MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds


class TradeFetcher:
    """Fetches trades from Polymarket Data-API."""

    def __init__(self, rate_limit_delay: float = RATE_LIMIT_DELAY):
        self.rate_limit_delay = rate_limit_delay
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "polytrader-backfill/1.0",
        })

    def fetch_trades(
        self,
        condition_id: str,
        limit: int = 10000,
        offset: int = 0,
    ) -> list[dict]:
        """Fetch trades for a market from Data-API.

        Args:
            condition_id: Market condition ID (hex format)
            limit: Max trades to fetch per request (max 10000)
            offset: Pagination offset

        Returns:
            List of trade records
        """
        params = {
            "market": condition_id,
            "limit": min(limit, 10000),
            "offset": offset,
        }

        for attempt in range(MAX_RETRIES):
            try:
                response = self.session.get(
                    TRADES_ENDPOINT,
                    params=params,
                    timeout=30,
                )
                response.raise_for_status()
                time.sleep(self.rate_limit_delay)
                return response.json()

            except requests.exceptions.RequestException as e:
                logger.warning(
                    "trade_fetch_failed",
                    condition_id=condition_id[:20],
                    attempt=attempt + 1,
                    error=str(e),
                )
                if attempt < MAX_RETRIES - 1:
                    time.sleep(RETRY_DELAY * (attempt + 1))
                else:
                    raise

        return []

    def fetch_all_trades(self, condition_id: str) -> list[dict]:
        """Fetch all trades for a market with pagination.

        Args:
            condition_id: Market condition ID

        Returns:
            Complete list of trades for the market
        """
        all_trades = []
        offset = 0
        limit = 10000

        while True:
            trades = self.fetch_trades(condition_id, limit=limit, offset=offset)

            if not trades:
                break

            all_trades.extend(trades)
            logger.debug(
                "trades_fetched",
                condition_id=condition_id[:20],
                batch_size=len(trades),
                total_so_far=len(all_trades),
            )

            if len(trades) < limit:
                break

            offset += limit

        return all_trades


class OHLCVBuilder:
    """Builds OHLCV bars from trade data."""

    @staticmethod
    def build_ohlcv(
        trades: list[dict],
        market_id: str,
        outcome_id_map: dict[str, str],
        timeframe: str = "1h",
    ) -> list[OHLCVBar]:
        """Convert trade ticks to OHLCV bars.

        Args:
            trades: List of trade records from Data-API
            market_id: Market ID (for database FK)
            outcome_id_map: Dict mapping outcome name ("Yes"/"No") to outcome_id
            timeframe: Aggregation period (1h, 5m, etc.)

        Returns:
            List of OHLCVBar objects
        """
        if not trades:
            return []

        # Convert to DataFrame
        df = pd.DataFrame(trades)

        # Parse timestamp (unix seconds)
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)

        # Convert price and size to float
        df["price"] = df["price"].astype(float)
        df["size"] = df["size"].astype(float)

        # Map timeframe string to pandas freq
        freq_map = {
            "1m": "1min",
            "5m": "5min",
            "15m": "15min",
            "1h": "1h",
            "4h": "4h",
            "1d": "1D",
        }
        freq = freq_map.get(timeframe, "1h")

        # Map timeframe string to Timeframe enum
        timeframe_enum_map = {
            "1m": Timeframe.MINUTE_1,
            "5m": Timeframe.MINUTE_5,
            "15m": Timeframe.MINUTE_15,
            "1h": Timeframe.HOUR_1,
            "4h": Timeframe.HOUR_4,
            "1d": Timeframe.DAY_1,
        }
        tf_enum = timeframe_enum_map.get(timeframe, Timeframe.HOUR_1)

        # Group by outcome and resample
        bars = []
        for outcome_name in df["outcome"].unique():
            # Get the outcome_id from the map
            outcome_id = outcome_id_map.get(outcome_name)
            if not outcome_id:
                logger.warning(
                    "outcome_not_found",
                    outcome_name=outcome_name,
                    market_id=market_id,
                    available_outcomes=list(outcome_id_map.keys()),
                )
                continue
                
            outcome_df = df[df["outcome"] == outcome_name].copy()

            # Resample to OHLCV
            ohlcv = outcome_df.resample(freq, on="timestamp").agg({
                "price": ["first", "max", "min", "last"],
                "size": "sum",
            })

            # Flatten column names
            ohlcv.columns = ["open", "high", "low", "close", "volume"]
            ohlcv = ohlcv.dropna()

            # Create OHLCVBar objects
            for ts, row in ohlcv.iterrows():
                # Skip bars with zero prices (can happen with sparse data)
                if row["open"] <= 0 or row["close"] <= 0:
                    continue

                try:
                    bar = OHLCVBar(
                        market_id=market_id,
                        outcome_id=outcome_id,
                        timestamp=ts.to_pydatetime().replace(tzinfo=None),
                        timeframe=tf_enum,
                        open=Decimal(str(row["open"])),
                        high=Decimal(str(row["high"])),
                        low=Decimal(str(row["low"])),
                        close=Decimal(str(row["close"])),
                        volume=Decimal(str(row["volume"])),
                    )
                    bars.append(bar)
                except Exception as e:
                    logger.warning(
                        "bar_creation_failed",
                        timestamp=str(ts),
                        outcome=outcome_name,
                        error=str(e),
                    )

        return bars


class BackfillProgress:
    """Tracks backfill progress for resumability."""

    def __init__(self, progress_file: Path):
        self.progress_file = progress_file
        self.processed: set[str] = set()
        self.failed: set[str] = set()
        self.no_data: set[str] = set()
        self._load()

    def _load(self):
        """Load progress from file."""
        if self.progress_file.exists():
            with open(self.progress_file, "r") as f:
                for line in f:
                    parts = line.strip().split(",")
                    if len(parts) >= 2:
                        status, cid = parts[0], parts[1]
                        if status == "processed":
                            self.processed.add(cid)
                        elif status == "failed":
                            self.failed.add(cid)
                        elif status == "no_data":
                            self.no_data.add(cid)

    def mark_processed(self, condition_id: str, bar_count: int):
        """Mark a market as processed."""
        self.processed.add(condition_id)
        with open(self.progress_file, "a") as f:
            f.write(f"processed,{condition_id},{bar_count}\n")

    def mark_failed(self, condition_id: str, error: str):
        """Mark a market as failed."""
        self.failed.add(condition_id)
        with open(self.progress_file, "a") as f:
            f.write(f"failed,{condition_id},{error[:50]}\n")

    def mark_no_data(self, condition_id: str):
        """Mark a market as having no trade data."""
        self.no_data.add(condition_id)
        with open(self.progress_file, "a") as f:
            f.write(f"no_data,{condition_id},0\n")

    def is_processed(self, condition_id: str) -> bool:
        """Check if market was already processed (or failed, to skip on resume)."""
        return (
            condition_id in self.processed
            or condition_id in self.no_data
            or condition_id in self.failed
        )

    def get_stats(self) -> dict:
        """Get progress statistics."""
        return {
            "processed": len(self.processed),
            "failed": len(self.failed),
            "no_data": len(self.no_data),
        }


def get_markets_needing_backfill(
    session,
    limit: Optional[int] = None,
    only_resolved: bool = True,
) -> list[dict]:
    """Get markets that need OHLCV backfill.

    Args:
        session: Database session
        limit: Max markets to return
        only_resolved: Only return resolved markets

    Returns:
        List of market records with market_id (for FK) and condition_id (for API)
    """
    from sqlalchemy import text
    
    # Query resolved markets with condition_id that don't have OHLCV data
    # Use m.id as market_id (for FK constraint) and condition_id (for API calls)
    query = """
    SELECT DISTINCT m.id as market_id, m.condition_id, m.question, m.status, m.resolution_date
    FROM markets m
    LEFT JOIN (
        SELECT DISTINCT market_id FROM ohlcv_bars
    ) o ON m.id = o.market_id
    WHERE m.condition_id IS NOT NULL
      AND o.market_id IS NULL
    """

    if only_resolved:
        query += " AND m.status = 'resolved'"

    query += " ORDER BY m.resolution_date DESC NULLS LAST"

    if limit:
        query += f" LIMIT {limit}"

    result = session.execute(text(query))
    rows = result.fetchall()

    return [
        {
            "market_id": row[0],  # Use for storing in DB (FK constraint)
            "condition_id": row[1],  # Use for API calls
            "question": row[2],
            "status": row[3],
            "resolution_date": row[4],
        }
        for row in rows
    ]


def get_outcome_ids_for_market(session, market_id: str) -> dict[str, str]:
    """Get outcome IDs for a market.
    
    Args:
        session: Database session
        market_id: Market ID
        
    Returns:
        Dict mapping outcome name ("Yes"/"No") to outcome_id
    """
    from sqlalchemy import text
    
    query = """
    SELECT id, name FROM outcomes WHERE market_id = :market_id
    """
    result = session.execute(text(query), {"market_id": market_id})
    rows = result.fetchall()
    
    return {row[1]: row[0] for row in rows}


def backfill_market(
    condition_id: str,
    market_id: str,
    outcome_id_map: dict[str, str],
    fetcher: TradeFetcher,
    builder: OHLCVBuilder,
    ohlcv_repo: OHLCVBarRepository,
    timeframe: str = "1h",
) -> tuple[int, int]:
    """Backfill OHLCV data for a single market.

    Args:
        condition_id: Market condition ID (for API calls)
        market_id: Market ID (for database FK)
        outcome_id_map: Dict mapping outcome name to outcome_id
        fetcher: Trade fetcher instance
        builder: OHLCV builder instance
        ohlcv_repo: OHLCV repository for storage
        timeframe: Bar timeframe

    Returns:
        Tuple of (trade_count, bar_count)
    """
    # Fetch all trades using condition_id
    trades = fetcher.fetch_all_trades(condition_id)

    if not trades:
        return (0, 0)

    # Build OHLCV bars using market_id for DB storage
    bars = builder.build_ohlcv(trades, market_id, outcome_id_map, timeframe)

    if not bars:
        return (len(trades), 0)

    # Store using bulk upsert (handles duplicates)
    created, _ = ohlcv_repo.bulk_create_or_update(bars)

    return (len(trades), len(bars))


def run_backfill(
    test_mode: bool = False,
    limit: Optional[int] = None,
    timeframe: str = "1h",
    resume: bool = True,
    only_resolved: bool = True,
):
    """Run the backfill process.

    Args:
        test_mode: Run in test mode with verbose output
        limit: Max markets to process
        timeframe: OHLCV bar timeframe
        resume: Resume from previous progress
        only_resolved: Only process resolved markets
    """
    # Initialize components
    settings = get_settings()
    db = Database(database_url=settings.database_url)
    fetcher = TradeFetcher()
    builder = OHLCVBuilder()

    # Progress tracking
    progress_file = project_root / "logs" / "backfill_trades_progress.csv"
    progress_file.parent.mkdir(parents=True, exist_ok=True)

    if not resume and progress_file.exists():
        progress_file.unlink()

    progress = BackfillProgress(progress_file)

    # Get markets to process (use context manager)
    with db.session() as session:
        markets = get_markets_needing_backfill(session, limit=limit, only_resolved=only_resolved)

    if not markets:
        logger.info("no_markets_to_process")
        print("\nNo markets need backfill!")
        return

    # Filter out already processed
    if resume:
        markets = [m for m in markets if not progress.is_processed(m["condition_id"])]

    total_markets = len(markets)
    logger.info(
        "backfill_starting",
        total_markets=total_markets,
        timeframe=timeframe,
        test_mode=test_mode,
    )

    print(f"\n{'='*60}", flush=True)
    print(f"Data-API Trades Backfill", flush=True)
    print(f"{'='*60}", flush=True)
    print(f"Markets to process: {total_markets}", flush=True)
    print(f"Timeframe: {timeframe}", flush=True)
    print(f"Mode: {'TEST' if test_mode else 'PRODUCTION'}", flush=True)
    print(f"Resume: skipping processed, no_data, and failed", flush=True)
    print(f"{'='*60}\n", flush=True)

    # Process markets
    total_trades = 0
    total_bars = 0
    successful = 0
    failed = 0
    no_data = 0

    start_time = time.time()

    for i, market in enumerate(markets, 1):
        market_id = market["market_id"]
        condition_id = market["condition_id"]
        question = market.get("question", "")[:50]

        try:
            # Use context manager for each market to ensure proper commit/rollback
            with db.session() as session:
                ohlcv_repo = OHLCVBarRepository(session)
                
                # Get outcome IDs for this market
                outcome_id_map = get_outcome_ids_for_market(session, market_id)
                
                if not outcome_id_map:
                    progress.mark_no_data(condition_id)
                    no_data += 1
                    status = "⚠️  No outcomes in DB"
                    print(
                        f"[{i:5}/{total_markets}] {condition_id[:16]}... "
                        f"{status:40}"
                    )
                    continue
                
                trade_count, bar_count = backfill_market(
                    condition_id,
                    market_id,
                    outcome_id_map,
                    fetcher,
                    builder,
                    ohlcv_repo,
                    timeframe,
                )

                if trade_count == 0:
                    progress.mark_no_data(condition_id)
                    no_data += 1
                    status = "⚠️  No trades"
                else:
                    progress.mark_processed(condition_id, bar_count)
                    session.commit()
                    successful += 1
                    total_trades += trade_count
                    total_bars += bar_count
                    status = f"✓ {trade_count:,} trades → {bar_count:,} bars"

            # Progress output
            elapsed = time.time() - start_time
            rate = i / elapsed if elapsed > 0 else 0
            eta = (total_markets - i) / rate if rate > 0 else 0

            print(
                f"[{i:5}/{total_markets}] {condition_id[:16]}... "
                f"{status:40} "
                f"[{rate:.1f}/s, ETA: {eta/60:.1f}m]",
                flush=True,
            )

            if test_mode:
                print(f"           {question}...")

        except Exception as e:
            progress.mark_failed(condition_id, str(e))
            failed += 1
            logger.error(
                "market_backfill_failed",
                condition_id=condition_id,
                error=str(e),
            )
            print(
                f"[{i:5}/{total_markets}] {condition_id[:16]}... ✗ Error: {str(e)[:40]}",
                flush=True,
            )

    # Final summary
    elapsed = time.time() - start_time
    print(f"\n{'='*60}")
    print(f"Backfill Complete")
    print(f"{'='*60}")
    print(f"Markets processed: {successful + no_data + failed}")
    print(f"  - Successful: {successful}")
    print(f"  - No data: {no_data}")
    print(f"  - Failed: {failed}")
    print(f"Total trades fetched: {total_trades:,}")
    print(f"Total OHLCV bars created: {total_bars:,}")
    print(f"Time elapsed: {elapsed/60:.1f} minutes")
    print(f"Rate: {(successful + no_data + failed) / elapsed:.1f} markets/sec")
    print(f"{'='*60}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Backfill OHLCV data from Data-API trades"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run in test mode with verbose output",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Process all resolved markets",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Limit number of markets to process",
    )
    parser.add_argument(
        "--timeframe",
        type=str,
        default="1h",
        choices=["1m", "5m", "15m", "1h", "4h", "1d"],
        help="OHLCV bar timeframe (default: 1h)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=True,
        help="Resume from previous progress (default: True)",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Start fresh, don't resume",
    )
    parser.add_argument(
        "--include-open",
        action="store_true",
        help="Include open markets (default: resolved only)",
    )

    args = parser.parse_args()

    # Set limit for test mode
    if args.test and args.limit is None:
        args.limit = 10

    run_backfill(
        test_mode=args.test,
        limit=args.limit,
        timeframe=args.timeframe,
        resume=not args.no_resume,
        only_resolved=not args.include_open,
    )


if __name__ == "__main__":
    main()
