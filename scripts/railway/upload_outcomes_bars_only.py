#!/usr/bin/env python3
"""
Upload outcomes and OHLCV bars for markets that already exist in Railway.

Skips markets upload entirely (already have 78k markets).
Only uploads data for markets that exist in target.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, select, func, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.dialects.postgresql import insert
from tqdm import tqdm
from polytrader.data.storage.models import OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

BATCH_SIZE_OUTCOMES = 1000
BATCH_SIZE_OHLCV = 5000


def get_engines():
    """Get source and target database engines."""
    source_url = "postgresql://polytrader@localhost:5432/polytrader"
    target_url = os.environ.get("DATABASE_URL")

    if not target_url:
        print("ERROR: DATABASE_URL not set")
        sys.exit(1)

    if "postgres.railway.internal" in target_url:
        print("Converting Railway URL to public proxy...")
        target_url = target_url.replace("postgres.railway.internal", "turntable.proxy.rlwy.net")
        target_url = target_url.replace(":5432/", ":55916/")

    source_engine = create_engine(source_url, pool_size=5, max_overflow=10, pool_pre_ping=True)
    target_engine = create_engine(target_url, pool_size=5, max_overflow=10, pool_pre_ping=True)

    return source_engine, target_engine


def get_existing_market_ids(target_session):
    """Get market IDs that exist in Railway."""
    result = target_session.execute(text("SELECT id FROM markets"))
    return set(row[0] for row in result)


def upload_outcomes(source_session, target_session, valid_market_ids):
    """Upload outcomes for markets that exist in target."""
    logger.info("uploading_outcomes")

    # Count outcomes for valid markets in source
    total = source_session.execute(
        text(f"SELECT COUNT(*) FROM outcomes WHERE market_id IN :ids"),
        {"ids": tuple(valid_market_ids)}
    ).scalar() if valid_market_ids else 0

    logger.info("outcomes_total", total=total)
    print(f"Total outcomes to upload: {total:,}")

    if total == 0:
        return 0

    rows_uploaded = 0
    batch = []
    pbar = tqdm(total=total, desc="Uploading outcomes", unit="rows")

    # Query outcomes for valid markets
    query = select(OutcomeModel).where(OutcomeModel.market_id.in_(valid_market_ids)).order_by(OutcomeModel.id)

    offset = 0
    while offset < total:
        batch_query = query.limit(BATCH_SIZE_OUTCOMES).offset(offset)
        outcomes = source_session.execute(batch_query).scalars().all()

        if not outcomes:
            break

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
                logger.warning(f"Batch error: {e}, skipping")
            batch = []

        offset += BATCH_SIZE_OUTCOMES

    pbar.close()
    return rows_uploaded


def upload_ohlcv_bars(source_session, target_session, valid_outcome_ids):
    """Upload OHLCV bars for outcomes that exist in target."""
    logger.info("uploading_ohlcv_bars")

    # Count bars for valid outcomes in source
    total = source_session.execute(
        text(f"SELECT COUNT(*) FROM ohlcv_bars WHERE outcome_id IN :ids"),
        {"ids": tuple(valid_outcome_ids)}
    ).scalar() if valid_outcome_ids else 0

    logger.info("ohlcv_total", total=total)
    print(f"Total OHLCV bars to upload: {total:,}")

    if total == 0:
        return 0

    rows_uploaded = 0
    batch = []
    pbar = tqdm(total=total, desc="Uploading OHLCV bars", unit="rows")

    query = select(OHLCVBarModel).where(OHLCVBarModel.outcome_id.in_(valid_outcome_ids)).order_by(OHLCVBarModel.id)

    offset = 0
    while offset < total:
        batch_query = query.limit(BATCH_SIZE_OHLCV).offset(offset)
        bars = source_session.execute(batch_query).scalars().all()

        if not bars:
            break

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
                logger.warning(f"Batch error: {e}, skipping")
            batch = []

        offset += BATCH_SIZE_OHLCV

    pbar.close()
    return rows_uploaded


def main():
    print("=" * 80)
    print("UPLOAD OUTCOMES & OHLCV BARS (FOR EXISTING MARKETS)")
    print("=" * 80)
    print()

    source_engine, target_engine = get_engines()
    SourceSession = sessionmaker(bind=source_engine)
    TargetSession = sessionmaker(bind=target_engine)

    print("✓ Connected to databases")
    print()

    with SourceSession() as source_session, TargetSession() as target_session:
        # Get market IDs that exist in Railway
        print("[1/3] Getting existing market IDs from Railway...")
        valid_market_ids = get_existing_market_ids(target_session)
        print(f"      Found {len(valid_market_ids):,} markets in Railway")
        print()

        # Upload outcomes for those markets
        print("[2/3] Uploading outcomes...")
        outcomes_count = upload_outcomes(source_session, target_session, valid_market_ids)
        print(f"      ✓ Uploaded {outcomes_count:,} outcomes")
        print()

        # Get outcome IDs that now exist in Railway
        result = target_session.execute(text("SELECT id FROM outcomes"))
        valid_outcome_ids = set(row[0] for row in result)
        print(f"      Total outcomes in Railway: {len(valid_outcome_ids):,}")
        print()

        # Upload OHLCV bars for those outcomes
        print("[3/3] Uploading OHLCV bars...")
        bars_count = upload_ohlcv_bars(source_session, target_session, valid_outcome_ids)
        print(f"      ✓ Uploaded {bars_count:,} OHLCV bars")
        print()

    print("=" * 80)
    print("✓ UPLOAD COMPLETE")
    print("=" * 80)
    print()
    print("Next: railway run python scripts/railway/validate_full_backfill_upload.py")


if __name__ == "__main__":
    main()
