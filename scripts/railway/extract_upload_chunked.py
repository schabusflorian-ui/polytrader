#!/usr/bin/env python3
"""
Extract and upload full backfill data in chunks to manage disk space.

Strategy:
1. Extract markets (small) to file, upload, delete
2. Extract outcomes (small) to file, upload, delete
3. Extract OHLCV bars in 500k bar chunks, upload each, delete

This keeps disk usage under 500MB while uploading 7.7M bars.
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
import json
import tempfile
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

SOURCE_DB = "postgresql://polytrader:polytrader@localhost:5432/polytrader"
TARGET_DB = os.environ.get("RAILWAY_DATABASE_URL") or os.environ.get("DATABASE_URL")

BATCH_SIZE_WRITE = 5000
CHUNK_SIZE = 500000  # 500k bars per chunk


def get_source_session():
    """Connect to local database."""
    engine = create_engine(SOURCE_DB, pool_size=5, max_overflow=10)
    return sessionmaker(bind=engine)()


def get_target_session():
    """Connect to Railway database."""
    if not TARGET_DB:
        print("ERROR: DATABASE_URL or RAILWAY_DATABASE_URL not set")
        sys.exit(1)
    engine = create_engine(TARGET_DB, pool_size=5, max_overflow=10)
    return sessionmaker(bind=engine)()


def extract_and_upload_markets():
    """Extract markets to temp file and upload."""
    print("[1/3] Extracting and uploading markets...")

    source = get_source_session()
    target = get_target_session()

    try:
        # Set target timeouts
        target.execute(text("SET statement_timeout = '600s'"))
        target.execute(text("SET lock_timeout = '30s'"))
        target.commit()

        # Count
        total = source.query(func.count(MarketModel.id)).scalar()
        print(f"  Total markets: {total:,}")

        # Extract to temp file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            temp_file = f.name
            query = select(MarketModel).order_by(MarketModel.id)

            offset = 0
            pbar = tqdm(total=total, desc="  Extracting", unit="rows")

            while offset < total:
                batch_query = query.limit(5000).offset(offset)
                markets = source.execute(batch_query).scalars().all()

                for market in markets:
                    market_dict = {
                        "id": market.id,
                        "slug": market.slug,
                        "question": market.question,
                        "description": market.description,
                        "category": market.category,
                        "status": market.status,
                        "market_type": market.market_type,
                        "condition_id": market.condition_id,
                        "start_date": market.start_date.isoformat() if market.start_date else None,
                        "end_date": market.end_date.isoformat() if market.end_date else None,
                        "resolution_date": market.resolution_date.isoformat() if market.resolution_date else None,
                        "resolved_outcome_id": market.resolved_outcome_id,
                        "volume_total": str(market.volume_total) if market.volume_total else "0",
                        "volume_24h": str(market.volume_24h) if market.volume_24h else "0",
                        "liquidity": str(market.liquidity) if market.liquidity else "0",
                    }
                    f.write(json.dumps(market_dict) + "\n")

                pbar.update(len(markets))
                offset += 5000

            pbar.close()

        # Upload
        pbar = tqdm(total=total, desc="  Uploading", unit="rows")

        with open(temp_file) as f:
            batch = []
            for line in f:
                market = json.loads(line)

                for date_field in ["start_date", "end_date", "resolution_date"]:
                    if market.get(date_field):
                        market[date_field] = datetime.fromisoformat(market[date_field])

                for decimal_field in ["volume_total", "volume_24h", "liquidity"]:
                    if market.get(decimal_field):
                        market[decimal_field] = Decimal(market[decimal_field])

                market["created_at"] = datetime.now(timezone.utc)
                market["updated_at"] = datetime.now(timezone.utc)

                batch.append(market)

                if len(batch) >= BATCH_SIZE_WRITE:
                    stmt = insert(MarketModel).values(batch)
                    stmt = stmt.on_conflict_do_update(
                        index_elements=["id"],
                        set_={"question": stmt.excluded.question, "updated_at": stmt.excluded.updated_at},
                    )
                    target.execute(stmt)
                    target.commit()
                    pbar.update(len(batch))
                    batch = []

            if batch:
                stmt = insert(MarketModel).values(batch)
                stmt = stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={"question": stmt.excluded.question},
                )
                target.execute(stmt)
                target.commit()
                pbar.update(len(batch))

        pbar.close()

        # Cleanup
        Path(temp_file).unlink()
        print(f"  ✓ {total:,} markets uploaded")

    finally:
        source.close()
        target.close()


def extract_and_upload_outcomes():
    """Extract outcomes to temp file and upload."""
    print("[2/3] Extracting and uploading outcomes...")

    source = get_source_session()
    target = get_target_session()

    try:
        # Set target timeouts
        target.execute(text("SET statement_timeout = '600s'"))
        target.execute(text("SET lock_timeout = '30s'"))
        target.commit()

        # Count
        total = source.query(func.count(OutcomeModel.id)).scalar()
        print(f"  Total outcomes: {total:,}")

        # Extract to temp file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
            temp_file = f.name
            query = select(OutcomeModel).order_by(OutcomeModel.market_id, OutcomeModel.id)

            offset = 0
            pbar = tqdm(total=total, desc="  Extracting", unit="rows")

            while offset < total:
                batch_query = query.limit(5000).offset(offset)
                outcomes = source.execute(batch_query).scalars().all()

                for outcome in outcomes:
                    outcome_dict = {
                        "id": outcome.id,
                        "market_id": outcome.market_id,
                        "name": outcome.name,
                        "clob_token_id": outcome.clob_token_id,
                        "price": str(outcome.price) if outcome.price else None,
                        "resolved_price": str(outcome.resolved_price) if outcome.resolved_price else None,
                        "is_winning": outcome.is_winning,
                    }
                    f.write(json.dumps(outcome_dict) + "\n")

                pbar.update(len(outcomes))
                offset += 5000

            pbar.close()

        # Upload
        pbar = tqdm(total=total, desc="  Uploading", unit="rows")

        with open(temp_file) as f:
            batch = []
            for line in f:
                outcome = json.loads(line)

                if outcome.get("price"):
                    outcome["price"] = Decimal(outcome["price"])
                if outcome.get("resolved_price"):
                    outcome["resolved_price"] = Decimal(outcome["resolved_price"])

                outcome["created_at"] = datetime.now(timezone.utc)
                outcome["updated_at"] = datetime.now(timezone.utc)

                batch.append(outcome)

                if len(batch) >= BATCH_SIZE_WRITE:
                    stmt = insert(OutcomeModel).values(batch)
                    stmt = stmt.on_conflict_do_update(
                        constraint="uq_outcomes_market_name",
                        set_={"price": stmt.excluded.price, "updated_at": stmt.excluded.updated_at},
                    )
                    target.execute(stmt)
                    target.commit()
                    pbar.update(len(batch))
                    batch = []

            if batch:
                stmt = insert(OutcomeModel).values(batch)
                stmt = stmt.on_conflict_do_update(
                    constraint="uq_outcomes_market_name",
                    set_={"price": stmt.excluded.price},
                )
                target.execute(stmt)
                target.commit()
                pbar.update(len(batch))

        pbar.close()

        # Cleanup
        Path(temp_file).unlink()
        print(f"  ✓ {total:,} outcomes uploaded")

    finally:
        source.close()
        target.close()


def extract_and_upload_ohlcv_chunked():
    """Extract and upload OHLCV bars in chunks to manage disk space."""
    print("[3/3] Extracting and uploading OHLCV bars (chunked)...")

    source = get_source_session()
    target = get_target_session()

    try:
        # Set target timeouts
        target.execute(text("SET statement_timeout = '600s'"))
        target.execute(text("SET lock_timeout = '30s'"))
        target.commit()

        # Count total
        total = source.query(func.count(OHLCVBarModel.id)).scalar()
        print(f"  Total bars: {total:,}")
        print(f"  Processing in chunks of {CHUNK_SIZE:,}...")
        print()

        chunk_num = 0
        processed = 0

        while processed < total:
            chunk_num += 1
            chunk_start = processed
            chunk_end = min(processed + CHUNK_SIZE, total)
            chunk_count = chunk_end - chunk_start

            print(f"  Chunk {chunk_num}: bars {chunk_start:,} - {chunk_end:,}")

            # Extract chunk to temp file
            with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
                temp_file = f.name
                query = (
                    select(OHLCVBarModel)
                    .order_by(OHLCVBarModel.id)
                    .limit(CHUNK_SIZE)
                    .offset(chunk_start)
                )

                bars = source.execute(query).scalars().all()

                for bar in bars:
                    bar_dict = {
                        "market_id": bar.market_id,
                        "outcome_id": bar.outcome_id,
                        "timestamp": bar.timestamp.isoformat(),
                        "timeframe": bar.timeframe,
                        "open": str(bar.open),
                        "high": str(bar.high),
                        "low": str(bar.low),
                        "close": str(bar.close),
                        "volume": str(bar.volume),
                    }
                    f.write(json.dumps(bar_dict) + "\n")

            # Upload chunk
            pbar = tqdm(total=chunk_count, desc="    Uploading", unit="rows", leave=False)

            with open(temp_file) as f:
                batch = []
                for line in f:
                    bar = json.loads(line)

                    bar["timestamp"] = datetime.fromisoformat(bar["timestamp"])

                    for field in ["open", "high", "low", "close", "volume"]:
                        bar[field] = Decimal(bar[field])

                    bar["created_at"] = datetime.now(timezone.utc)

                    batch.append(bar)

                    if len(batch) >= BATCH_SIZE_WRITE:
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
                        target.execute(stmt)
                        target.commit()
                        pbar.update(len(batch))
                        batch = []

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
                    target.execute(stmt)
                    target.commit()
                    pbar.update(len(batch))

            pbar.close()

            # Cleanup temp file
            Path(temp_file).unlink()

            processed += CHUNK_SIZE
            percent = min(100, int(processed / total * 100))
            print(f"    ✓ Chunk complete ({percent}%)")
            print()

        print(f"  ✓ {total:,} OHLCV bars uploaded")

    finally:
        source.close()
        target.close()


def main():
    print("=" * 80)
    print("FULL BACKFILL EXTRACT & UPLOAD (CHUNKED)")
    print("=" * 80)
    print()

    extract_and_upload_markets()
    print()
    extract_and_upload_outcomes()
    print()
    extract_and_upload_ohlcv_chunked()

    print()
    print("=" * 80)
    print("✓ UPLOAD COMPLETE - All data uploaded to Railway!")
    print("=" * 80)


if __name__ == "__main__":
    main()
