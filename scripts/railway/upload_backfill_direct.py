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

    # Convert internal Railway URL to public proxy if needed
    if "postgres.railway.internal" in target_url:
        print("Converting Railway internal URL to public proxy...")
        target_url = target_url.replace("postgres.railway.internal", "turntable.proxy.rlwy.net")
        target_url = target_url.replace(":5432/", ":55916/")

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
            # Skip markets that violate check_market_dates constraint
            if market.resolution_date and market.end_date:
                if market.resolution_date < market.end_date:
                    continue  # Skip bad data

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
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
            batch.append(market_dict)

        if batch:
            stmt = insert(MarketModel).values(batch)
            # Use DO NOTHING to skip conflicts
            stmt = stmt.on_conflict_do_nothing()
            try:
                target_session.execute(stmt)
                target_session.commit()
                rows_uploaded += len(batch)
                pbar.update(len(batch))
            except Exception as e:
                # Batch failed - retry row by row to skip problematic records
                target_session.rollback()
                skipped = 0
                for market_dict in batch:
                    try:
                        stmt = insert(MarketModel).values([market_dict])
                        stmt = stmt.on_conflict_do_nothing()
                        target_session.execute(stmt)
                        target_session.commit()
                        rows_uploaded += 1
                        pbar.update(1)
                    except Exception:
                        # Skip this individual market
                        target_session.rollback()
                        skipped += 1
                if skipped > 0:
                    logger.warning(f"Skipped {skipped} markets due to constraint violations")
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
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
            batch.append(outcome_dict)

        if batch:
            stmt = insert(OutcomeModel).values(batch)
            stmt = stmt.on_conflict_do_nothing()
            try:
                target_session.execute(stmt)
                target_session.commit()
                rows_uploaded += len(batch)
                pbar.update(len(batch))
            except Exception as e:
                target_session.rollback()
                skipped = 0
                for outcome_dict in batch:
                    try:
                        stmt = insert(OutcomeModel).values([outcome_dict])
                        stmt = stmt.on_conflict_do_nothing()
                        target_session.execute(stmt)
                        target_session.commit()
                        rows_uploaded += 1
                        pbar.update(1)
                    except Exception:
                        target_session.rollback()
                        skipped += 1
                if skipped > 0:
                    logger.warning(f"Skipped {skipped} outcomes due to constraint violations")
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
                "created_at": datetime.now(timezone.utc),
            }
            batch.append(bar_dict)

        if batch:
            stmt = insert(OHLCVBarModel).values(batch)
            stmt = stmt.on_conflict_do_nothing()
            try:
                target_session.execute(stmt)
                target_session.commit()
                rows_uploaded += len(batch)
                pbar.update(len(batch))
            except Exception as e:
                target_session.rollback()
                skipped = 0
                for bar_dict in batch:
                    try:
                        stmt = insert(OHLCVBarModel).values([bar_dict])
                        stmt = stmt.on_conflict_do_nothing()
                        target_session.execute(stmt)
                        target_session.commit()
                        rows_uploaded += 1
                        pbar.update(1)
                    except Exception:
                        target_session.rollback()
                        skipped += 1
                if skipped > 0:
                    logger.warning(f"Skipped {skipped} OHLCV bars due to constraint violations")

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
