#!/usr/bin/env python3
"""
Upload full backfill data directly from local database to Railway.

No intermediate files - streams directly from source to destination.
Idempotent (uses UPSERT), resumable, and memory-efficient.

Usage:
    # Set both source and target databases
    export SOURCE_DATABASE_URL="postgresql://polytrader:password@localhost:5432/polytrader"
    export DATABASE_URL=$(railway variables get DATABASE_URL)

    python scripts/railway/upload_backfill_direct.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
from datetime import datetime
from decimal import Decimal
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# Configuration
BATCH_SIZE_MARKETS = 500
BATCH_SIZE_OUTCOMES = 1000
BATCH_SIZE_OHLCV = 5000


def get_source_db():
    """Get connection to local (source) database."""
    source_url = os.environ.get("SOURCE_DATABASE_URL")
    if not source_url:
        # Try default local connection
        source_url = "postgresql://polytrader:polytrader@localhost:5432/polytrader"

    engine = create_engine(
        source_url,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
    )
    return engine, sessionmaker(bind=engine)


def get_target_db():
    """Get connection to Railway (target) database."""
    target_url = os.environ.get("DATABASE_URL")
    if not target_url:
        print("ERROR: DATABASE_URL not set (target railway database)")
        sys.exit(1)

    engine = create_engine(
        target_url,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
    )
    return engine, sessionmaker(bind=engine)


def upload_markets(source_session, target_session):
    """Stream markets from source to target database."""
    logger.info("uploading_markets")

    # Set timeouts on target
    target_session.execute(text("SET statement_timeout = '600s'"))
    target_session.execute(text("SET lock_timeout = '30s'"))
    target_session.commit()

    # Count in source
    total = source_session.query(func.count(MarketModel.id)).scalar()
    logger.info("markets_total_count", total=total)

    query = select(MarketModel).order_by(MarketModel.id)

    batch = []
    rows_uploaded = 0

    pbar = tqdm(total=total, desc="Uploading markets", unit="rows")

    offset = 0
    while offset < total:
        batch_query = query.limit(BATCH_SIZE_MARKETS).offset(offset)
        markets = source_session.execute(batch_query).scalars().all()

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
                "start_date": market.start_date,
                "end_date": market.end_date,
                "resolution_date": market.resolution_date,
                "resolved_outcome_id": market.resolved_outcome_id,
                "volume_total": market.volume_total,
                "volume_24h": market.volume_24h,
                "liquidity": market.liquidity,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow(),
            }
            batch.append(market_dict)

        if batch:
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
            target_session.execute(stmt)
            target_session.commit()

            rows_uploaded += len(batch)
            pbar.update(len(batch))
            batch = []

        offset += BATCH_SIZE_MARKETS

    pbar.close()
    logger.info("markets_uploaded", count=rows_uploaded)
    return rows_uploaded


def upload_outcomes(source_session, target_session):
    """Stream outcomes from source to target database."""
    logger.info("uploading_outcomes")

    # Set timeouts on target
    target_session.execute(text("SET statement_timeout = '600s'"))
    target_session.execute(text("SET lock_timeout = '30s'"))
    target_session.commit()

    # Count in source
    total = source_session.query(func.count(OutcomeModel.id)).scalar()
    logger.info("outcomes_total_count", total=total)

    query = select(OutcomeModel).order_by(OutcomeModel.market_id, OutcomeModel.id)

    batch = []
    rows_uploaded = 0

    pbar = tqdm(total=total, desc="Uploading outcomes", unit="rows")

    offset = 0
    while offset < total:
        batch_query = query.limit(BATCH_SIZE_OUTCOMES).offset(offset)
        outcomes = source_session.execute(batch_query).scalars().all()

        for outcome in outcomes:
            outcome_dict = {
                "id": outcome.id,
                "market_id": outcome.market_id,
                "name": outcome.name,
                "clob_token_id": outcome.clob_token_id,
                "price": outcome.price,
                "resolved_price": outcome.resolved_price,
                "is_winning": outcome.is_winning,
                "created_at": datetime.utcnow(),
                "updated_at": datetime.utcnow(),
            }
            batch.append(outcome_dict)

        if batch:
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
            target_session.execute(stmt)
            target_session.commit()

            rows_uploaded += len(batch)
            pbar.update(len(batch))
            batch = []

        offset += BATCH_SIZE_OUTCOMES

    pbar.close()
    logger.info("outcomes_uploaded", count=rows_uploaded)
    return rows_uploaded


def upload_ohlcv_bars(source_session, target_session):
    """Stream OHLCV bars from source to target database."""
    logger.info("uploading_ohlcv_bars")

    # Set timeouts on target
    target_session.execute(text("SET statement_timeout = '600s'"))
    target_session.execute(text("SET lock_timeout = '30s'"))
    target_session.commit()

    # Count in source
    total = source_session.query(func.count(OHLCVBarModel.id)).scalar()
    logger.info("ohlcv_total_count", total=total)

    query = select(OHLCVBarModel).order_by(OHLCVBarModel.id)

    batch = []
    rows_uploaded = 0

    pbar = tqdm(total=total, desc="Uploading OHLCV bars", unit="rows")

    offset = 0
    while offset < total:
        batch_query = query.limit(BATCH_SIZE_OHLCV).offset(offset)
        bars = source_session.execute(batch_query).scalars().all()

        for bar in bars:
            bar_dict = {
                "market_id": bar.market_id,
                "outcome_id": bar.outcome_id,
                "timestamp": bar.timestamp,
                "timeframe": bar.timeframe,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
                "created_at": datetime.utcnow(),
            }
            batch.append(bar_dict)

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
            target_session.execute(stmt)
            target_session.commit()

            rows_uploaded += len(batch)
            pbar.update(len(batch))

            # Log progress every 500k rows
            if offset % 500000 == 0:
                logger.info(
                    "ohlcv_progress",
                    uploaded=rows_uploaded,
                    total=total,
                    percent=f"{rows_uploaded / total * 100:.1f}%",
                )

            batch = []

        offset += BATCH_SIZE_OHLCV

    pbar.close()
    logger.info("ohlcv_bars_uploaded", count=rows_uploaded)
    return rows_uploaded


def main():
    print("=" * 80)
    print("FULL BACKFILL DIRECT UPLOAD (NO INTERMEDIATE FILES)")
    print("=" * 80)
    print()

    # Get database connections
    print("Connecting to source database (local)...")
    source_engine, SourceSession = get_source_db()
    source_session = SourceSession()

    print("Connecting to target database (Railway)...")
    target_engine, TargetSession = get_target_db()
    target_session = TargetSession()

    print()

    try:
        # Upload markets
        print("[1/3] Uploading markets...")
        markets_count = upload_markets(source_session, target_session)
        print(f"✓ {markets_count:,} markets uploaded")
        print()

        # Upload outcomes
        print("[2/3] Uploading outcomes...")
        outcomes_count = upload_outcomes(source_session, target_session)
        print(f"✓ {outcomes_count:,} outcomes uploaded")
        print()

        # Upload OHLCV bars
        print("[3/3] Uploading OHLCV bars...")
        bars_count = upload_ohlcv_bars(source_session, target_session)
        print(f"✓ {bars_count:,} OHLCV bars uploaded")
        print()

        print("=" * 80)
        print("UPLOAD COMPLETE")
        print("=" * 80)
        print(f"Markets:    {markets_count:,}")
        print(f"Outcomes:   {outcomes_count:,}")
        print(f"OHLCV Bars: {bars_count:,}")
        print()
        print("All data successfully uploaded to Railway!")

    finally:
        source_session.close()
        target_session.close()
        source_engine.dispose()
        target_engine.dispose()


if __name__ == "__main__":
    main()
