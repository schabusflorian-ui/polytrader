#!/usr/bin/env python3
"""
Upload Q4 2024 historical data to Railway database.

Features:
- Idempotent (uses PostgreSQL UPSERT - safe to retry on failure)
- Resumable (tracks progress, can resume from interruption)
- Progress tracking (shows rows processed and ETA)
- Batch processing (avoids memory issues and connection timeouts)

Usage:
    # Set Railway database URL
    export DATABASE_URL=$(railway variables get DATABASE_URL)

    # Or run via Railway CLI
    railway run python scripts/railway/upload_q4_2024_data.py

    # Resume from interruption
    python scripts/railway/upload_q4_2024_data.py --resume
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import json
import argparse
import gzip
import os
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# Configuration
INPUT_DIR = Path("data_exports/q4_2024")
PROGRESS_FILE = INPUT_DIR / "upload_progress.json"

BATCH_SIZE_MARKETS = 500
BATCH_SIZE_OUTCOMES = 1000
BATCH_SIZE_OHLCV = 5000


def load_progress() -> dict:
    """Load upload progress for resumability."""
    if not PROGRESS_FILE.exists():
        return {}
    with open(PROGRESS_FILE) as f:
        return json.load(f)


def save_progress(table: str, rows_uploaded: int):
    """Save upload progress."""
    progress = load_progress()
    progress[table] = {
        "rows_uploaded": rows_uploaded,
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
    PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(PROGRESS_FILE, "w") as f:
        json.dump(progress, f, indent=2)


def upload_markets(db: Database, file_path: Path, resume_from: int = 0) -> dict:
    """
    Upload markets using PostgreSQL UPSERT.

    Returns: {"total": int, "uploaded": int}
    """
    logger.info("uploading_markets", file=str(file_path), resume_from=resume_from)

    # Determine if file is gzipped
    is_gzipped = str(file_path).endswith('.gz')
    open_func = gzip.open if is_gzipped else open
    mode = 'rt' if is_gzipped else 'r'

    with db.session() as session:
        # Set timeouts to prevent hanging on locks
        session.execute(text("SET statement_timeout = '300s'"))
        session.execute(text("SET lock_timeout = '10s'"))
        session.commit()

        # Count total lines
        with open_func(file_path, mode) as f:
            total_lines = sum(1 for _ in f)

        # Process in batches
        batch = []
        rows_uploaded = 0

        with open_func(file_path, mode) as f:
            pbar = tqdm(
                total=total_lines,
                desc="Uploading markets",
                unit="rows",
                initial=resume_from,
            )

            for i, line in enumerate(f):
                if i < resume_from:
                    continue  # Skip already uploaded

                market = json.loads(line)

                # Convert date strings to datetime
                for date_field in ["start_date", "end_date", "resolution_date"]:
                    if market.get(date_field):
                        market[date_field] = datetime.fromisoformat(market[date_field])

                # Convert decimal strings
                for decimal_field in ["volume_total", "volume_24h", "liquidity"]:
                    if market.get(decimal_field):
                        market[decimal_field] = Decimal(market[decimal_field])

                # Remove bar_count (not in schema)
                market.pop("bar_count", None)

                # Set timestamps
                market["created_at"] = datetime.now(timezone.utc)
                market["updated_at"] = datetime.now(timezone.utc)

                batch.append(market)

                if len(batch) >= BATCH_SIZE_MARKETS:
                    # Try bulk upsert, fall back to individual rows if constraint violations
                    try:
                        stmt = insert(MarketModel).values(batch)
                        stmt = stmt.on_conflict_do_update(
                            index_elements=["id"],
                            set_={
                                "question": stmt.excluded.question,
                                "description": stmt.excluded.description,
                                "status": stmt.excluded.status,
                                "volume_total": stmt.excluded.volume_total,
                                "volume_24h": stmt.excluded.volume_24h,
                                "liquidity": stmt.excluded.liquidity,
                                "updated_at": stmt.excluded.updated_at,
                            },
                        )
                        session.execute(stmt)
                        session.commit()
                        rows_uploaded += len(batch)
                    except Exception as e:
                        # If bulk fails, try one by one to skip problematic rows
                        session.rollback()
                        for market in batch:
                            try:
                                stmt = insert(MarketModel).values([market])
                                stmt = stmt.on_conflict_do_update(
                                    index_elements=["id"],
                                    set_={"question": stmt.excluded.question},
                                )
                                session.execute(stmt)
                                session.commit()
                                rows_uploaded += 1
                            except Exception as row_error:
                                session.rollback()
                                logger.warning(f"Skipping market {market.get('id')}: {row_error}")

                    pbar.update(len(batch))
                    save_progress("markets", resume_from + rows_uploaded)
                    batch = []

            # Upload remaining
            if batch:
                try:
                    stmt = insert(MarketModel).values(batch)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["id"],
                        set_={
                            "question": stmt.excluded.question,
                            "updated_at": stmt.excluded.updated_at,
                        },
                    )
                    session.execute(stmt)
                    session.commit()
                    rows_uploaded += len(batch)
                except Exception as e:
                    session.rollback()
                    for market in batch:
                        try:
                            stmt = insert(MarketModel).values([market])
                            stmt = stmt.on_conflict_do_update(
                                index_elements=["id"],
                                set_={"question": stmt.excluded.question},
                            )
                            session.execute(stmt)
                            session.commit()
                            rows_uploaded += 1
                        except Exception as row_error:
                            session.rollback()
                            logger.warning(f"Skipping market {market.get('id')}: {row_error}")

                pbar.update(len(batch))

            pbar.close()

    logger.info("markets_uploaded", count=rows_uploaded)
    return {"total": rows_uploaded, "uploaded": rows_uploaded}


def upload_outcomes(db: Database, file_path: Path, resume_from: int = 0) -> dict:
    """
    Upload outcomes using PostgreSQL UPSERT.

    Returns: {"total": int, "uploaded": int}
    """
    logger.info("uploading_outcomes", file=str(file_path), resume_from=resume_from)

    # Determine if file is gzipped
    is_gzipped = str(file_path).endswith('.gz')
    open_func = gzip.open if is_gzipped else open
    mode = 'rt' if is_gzipped else 'r'

    with db.session() as session:
        session.execute(text("SET statement_timeout = '300s'"))
        session.execute(text("SET lock_timeout = '10s'"))
        session.commit()

        # Count total
        with open_func(file_path, mode) as f:
            total_lines = sum(1 for _ in f)

        batch = []
        rows_uploaded = 0

        with open_func(file_path, mode) as f:
            pbar = tqdm(
                total=total_lines,
                desc="Uploading outcomes",
                unit="rows",
                initial=resume_from,
            )

            for i, line in enumerate(f):
                if i < resume_from:
                    continue

                outcome = json.loads(line)

                # Convert decimal strings
                if outcome.get("price"):
                    outcome["price"] = Decimal(outcome["price"])
                if outcome.get("resolved_price"):
                    outcome["resolved_price"] = Decimal(outcome["resolved_price"])

                # Set timestamps
                outcome["created_at"] = datetime.now(timezone.utc)
                outcome["updated_at"] = datetime.now(timezone.utc)

                batch.append(outcome)

                if len(batch) >= BATCH_SIZE_OUTCOMES:
                    # Bulk upsert using unique constraint (market_id, name)
                    stmt = insert(OutcomeModel).values(batch)
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_outcomes_market_name",
                        set_={
                            "price": stmt.excluded.price,
                            "resolved_price": stmt.excluded.resolved_price,
                            "is_winning": stmt.excluded.is_winning,
                            "clob_token_id": stmt.excluded.clob_token_id,
                            "updated_at": stmt.excluded.updated_at,
                        },
                    )
                    session.execute(stmt)
                    session.commit()

                    rows_uploaded += len(batch)
                    pbar.update(len(batch))

                    save_progress("outcomes", resume_from + rows_uploaded)
                    batch = []

            # Upload remaining
            if batch:
                stmt = insert(OutcomeModel).values(batch)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_outcomes_market_name",
                    set_={
                        "price": stmt.excluded.price,
                        "updated_at": stmt.excluded.updated_at,
                    },
                )
                session.execute(stmt)
                session.commit()

                rows_uploaded += len(batch)
                pbar.update(len(batch))

            pbar.close()

    logger.info("outcomes_uploaded", count=rows_uploaded)
    return {"total": rows_uploaded, "uploaded": rows_uploaded}


def upload_ohlcv_bars(db: Database, file_path: Path, resume_from: int = 0) -> dict:
    """
    Upload OHLCV bars using bulk UPSERT.

    Returns: {"total": int, "uploaded": int}
    """
    logger.info("uploading_ohlcv_bars", file=str(file_path), resume_from=resume_from)

    # Determine if file is gzipped
    is_gzipped = str(file_path).endswith('.gz')
    open_func = gzip.open if is_gzipped else open
    mode = 'rt' if is_gzipped else 'r'

    with db.session() as session:
        session.execute(text("SET statement_timeout = '300s'"))
        session.execute(text("SET lock_timeout = '10s'"))
        session.commit()

        # Count total
        with open_func(file_path, mode) as f:
            total_lines = sum(1 for _ in f)

        batch = []
        rows_uploaded = 0

        with open_func(file_path, mode) as f:
            pbar = tqdm(
                total=total_lines,
                desc="Uploading OHLCV bars",
                unit="rows",
                initial=resume_from,
            )

            for i, line in enumerate(f):
                if i < resume_from:
                    continue

                bar = json.loads(line)

                # Convert timestamp
                bar["timestamp"] = datetime.fromisoformat(bar["timestamp"])

                # Convert decimals
                for field in ["open", "high", "low", "close", "volume"]:
                    bar[field] = Decimal(bar[field])

                # Set created_at
                bar["created_at"] = datetime.now(timezone.utc)

                batch.append(bar)

                if len(batch) >= BATCH_SIZE_OHLCV:
                    # Bulk upsert using unique constraint
                    stmt = insert(OHLCVBarModel).values(batch)
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_ohlcv_bars_market_outcome_timestamp_timeframe",
                        set_={
                            "open": stmt.excluded.open,
                            "high": stmt.excluded.high,
                            "low": stmt.excluded.low,
                            "close": stmt.excluded.close,
                            "volume": stmt.excluded.volume,
                        },
                    )
                    session.execute(stmt)
                    session.commit()

                    rows_uploaded += len(batch)
                    pbar.update(len(batch))

                    save_progress("ohlcv_bars", resume_from + rows_uploaded)
                    batch = []

            # Upload remaining
            if batch:
                stmt = insert(OHLCVBarModel).values(batch)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_ohlcv_bars_market_outcome_timestamp_timeframe",
                    set_={
                        "open": stmt.excluded.open,
                        "high": stmt.excluded.high,
                        "low": stmt.excluded.low,
                        "close": stmt.excluded.close,
                        "volume": stmt.excluded.volume,
                    },
                )
                session.execute(stmt)
                session.commit()

                rows_uploaded += len(batch)
                pbar.update(len(batch))

            pbar.close()

    logger.info("ohlcv_bars_uploaded", count=rows_uploaded)
    return {"total": rows_uploaded, "uploaded": rows_uploaded}


def main():
    parser = argparse.ArgumentParser(description="Upload Q4 2024 data to Railway")
    parser.add_argument("--resume", action="store_true", help="Resume from last saved progress")
    args = parser.parse_args()

    # Check if data files exist (support both .jsonl and .jsonl.gz)
    markets_file = INPUT_DIR / "markets.jsonl"
    if not markets_file.exists():
        markets_file = INPUT_DIR / "markets.jsonl.gz"
        if not markets_file.exists():
            print(f"ERROR: markets.jsonl or markets.jsonl.gz not found in {INPUT_DIR}")
            print("Please run scripts/railway/extract_q4_2024_data.py first")
            sys.exit(1)

    outcomes_file = INPUT_DIR / "outcomes.jsonl"
    if not outcomes_file.exists():
        outcomes_file = INPUT_DIR / "outcomes.jsonl.gz"
        if not outcomes_file.exists():
            print(f"ERROR: outcomes.jsonl or outcomes.jsonl.gz not found in {INPUT_DIR}")
            sys.exit(1)

    ohlcv_file = INPUT_DIR / "ohlcv_bars.jsonl"
    if not ohlcv_file.exists():
        ohlcv_file = INPUT_DIR / "ohlcv_bars.jsonl.gz"
        if not ohlcv_file.exists():
            print(f"ERROR: ohlcv_bars.jsonl or ohlcv_bars.jsonl.gz not found in {INPUT_DIR}")
            sys.exit(1)

    # Use RAILWAY_DATABASE_URL if provided, otherwise use default
    railway_db_url = os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if railway_db_url:
        logger.info("Using Railway database from environment variable")
        engine = create_engine(railway_db_url, pool_size=5, max_overflow=10, pool_pre_ping=True)
        SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

        class DBWrapper:
            def __init__(self, session_maker):
                self.SessionLocal = session_maker
                self.engine = engine

            def session(self):
                class SessionContext:
                    def __init__(self, session_maker):
                        self.session = session_maker()
                    def __enter__(self):
                        return self.session
                    def __exit__(self, *args):
                        self.session.close()

                return SessionContext(self.SessionLocal)

        db = DBWrapper(SessionLocal)
    else:
        db = get_database()  # Uses DATABASE_URL from settings

    # Load progress for resumability
    progress = load_progress() if args.resume else {}

    print("=" * 80)
    print("Q4 2024 DATA UPLOAD TO RAILWAY")
    print("=" * 80)
    try:
        print(f"Database: {db.engine.url.host}:{db.engine.url.port}")
    except:
        print(f"Database: {db.engine.url}")
    print()

    if args.resume and progress:
        print("Resuming from previous progress:")
        for table, info in progress.items():
            print(f"  {table}: {info['rows_uploaded']:,} rows uploaded")
        print()

    # Upload markets
    markets_resume = progress.get("markets", {}).get("rows_uploaded", 0)
    print(f"[1/3] Uploading markets (resume from {markets_resume:,})...")
    markets_stats = upload_markets(db, markets_file, markets_resume)
    print(f"   ✓ {markets_stats['uploaded']:,} markets uploaded")
    print()

    # Upload outcomes
    outcomes_resume = progress.get("outcomes", {}).get("rows_uploaded", 0)
    print(f"[2/3] Uploading outcomes (resume from {outcomes_resume:,})...")
    outcomes_stats = upload_outcomes(db, outcomes_file, outcomes_resume)
    print(f"   ✓ {outcomes_stats['uploaded']:,} outcomes uploaded")
    print()

    # Upload OHLCV bars
    ohlcv_resume = progress.get("ohlcv_bars", {}).get("rows_uploaded", 0)
    print(f"[3/3] Uploading OHLCV bars (resume from {ohlcv_resume:,})...")
    ohlcv_stats = upload_ohlcv_bars(db, ohlcv_file, ohlcv_resume)
    print(f"   ✓ {ohlcv_stats['uploaded']:,} OHLCV bars uploaded")
    print()

    print("=" * 80)
    print("UPLOAD COMPLETE")
    print("=" * 80)
    print(f"Markets: {markets_stats['uploaded']:,}")
    print(f"Outcomes: {outcomes_stats['uploaded']:,}")
    print(f"OHLCV Bars: {ohlcv_stats['uploaded']:,}")
    print()
    print("Next step: Validate upload using scripts/railway/validate_q4_2024_upload.py")


if __name__ == "__main__":
    main()
