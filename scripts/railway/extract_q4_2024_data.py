#!/usr/bin/env python3
"""
Extract Q4 2024 historical data from local database for Railway upload.

This script extracts:
- Markets with Q4 2024 OHLCV data (>= 100 bars)
- Outcomes for those markets
- OHLCV bars for Q4 2024 period

Output Format: JSONL (JSON Lines) for efficient streaming and resumability
- markets.jsonl (~8MB)
- outcomes.jsonl (~10MB)
- ohlcv_bars.jsonl (~130MB)

Usage:
    python scripts/railway/extract_q4_2024_data.py
    python scripts/railway/extract_q4_2024_data.py --compress  # gzip output
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import json
import argparse
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, and_, func
from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# Configuration
START_DATE = datetime(2024, 10, 1, tzinfo=timezone.utc)
END_DATE = datetime(2024, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
TIMEFRAME = "1h"
MIN_BARS_PER_MARKET = 100  # Same as backtest requirement
OUTPUT_DIR = Path("data_exports/q4_2024")


def extract_markets(db: Database, output_file: Path) -> tuple[int, set[str]]:
    """
    Extract markets that have Q4 2024 OHLCV data.

    Returns: (count, set of market_ids)
    """
    logger.info("extracting_markets", timeframe=TIMEFRAME, min_bars=MIN_BARS_PER_MARKET)

    with db.session() as session:
        # Query markets with >= 100 bars in Q4 2024
        query = (
            select(
                MarketModel.id,
                MarketModel.slug,
                MarketModel.question,
                MarketModel.description,
                MarketModel.category,
                MarketModel.status,
                MarketModel.market_type,
                MarketModel.start_date,
                MarketModel.end_date,
                MarketModel.resolution_date,
                MarketModel.resolved_outcome_id,
                MarketModel.condition_id,
                MarketModel.volume_total,
                MarketModel.volume_24h,
                MarketModel.liquidity,
                func.count(OHLCVBarModel.id).label("bar_count"),
            )
            .join(OHLCVBarModel, MarketModel.id == OHLCVBarModel.market_id)
            .where(
                and_(
                    OHLCVBarModel.timestamp >= START_DATE,
                    OHLCVBarModel.timestamp <= END_DATE,
                    OHLCVBarModel.timeframe == TIMEFRAME,
                )
            )
            .group_by(MarketModel.id)
            .having(func.count(OHLCVBarModel.id) >= MIN_BARS_PER_MARKET)
            .order_by(func.count(OHLCVBarModel.id).desc())
        )

        results = session.execute(query).all()

        # Write to JSONL
        market_ids = set()
        with open(output_file, "w") as f:
            for row in results:
                market_id = row.id
                market_ids.add(market_id)

                market_dict = {
                    "id": market_id,
                    "slug": row.slug,
                    "question": row.question,
                    "description": row.description,
                    "category": row.category,
                    "status": row.status,
                    "market_type": row.market_type,
                    "start_date": row.start_date.isoformat() if row.start_date else None,
                    "end_date": row.end_date.isoformat() if row.end_date else None,
                    "resolution_date": (
                        row.resolution_date.isoformat() if row.resolution_date else None
                    ),
                    "resolved_outcome_id": row.resolved_outcome_id,
                    "condition_id": row.condition_id,
                    "volume_total": str(row.volume_total) if row.volume_total else "0",
                    "volume_24h": str(row.volume_24h) if row.volume_24h else "0",
                    "liquidity": str(row.liquidity) if row.liquidity else "0",
                    "bar_count": row.bar_count,
                }

                f.write(json.dumps(market_dict) + "\n")

        logger.info("markets_extracted", count=len(results), file=str(output_file))
        return len(results), market_ids


def extract_outcomes(
    db: Database, market_ids: set[str], output_file: Path
) -> tuple[int, set[str]]:
    """
    Extract outcomes for markets with Q4 2024 data.

    Returns: (count, set of outcome_ids)
    """
    logger.info("extracting_outcomes", market_count=len(market_ids))

    with db.session() as session:
        query = (
            select(OutcomeModel)
            .where(OutcomeModel.market_id.in_(market_ids))
            .order_by(OutcomeModel.market_id, OutcomeModel.name)
        )

        results = session.execute(query).scalars().all()

        outcome_ids = set()
        with open(output_file, "w") as f:
            for outcome in results:
                outcome_ids.add(outcome.id)

                outcome_dict = {
                    "id": outcome.id,
                    "market_id": outcome.market_id,
                    "name": outcome.name,
                    "clob_token_id": outcome.clob_token_id,
                    "price": str(outcome.price) if outcome.price else None,
                    "resolved_price": (
                        str(outcome.resolved_price) if outcome.resolved_price else None
                    ),
                    "is_winning": outcome.is_winning,
                }

                f.write(json.dumps(outcome_dict) + "\n")

        logger.info("outcomes_extracted", count=len(results), file=str(output_file))
        return len(results), outcome_ids


def extract_ohlcv_bars(db: Database, market_ids: set[str], output_file: Path) -> int:
    """
    Extract OHLCV bars for Q4 2024 in batches.
    Stream to file to avoid memory issues.

    Returns: total count
    """
    BATCH_SIZE = 10000  # Process 10k bars at a time

    logger.info("extracting_ohlcv_bars", market_count=len(market_ids))

    with db.session() as session:
        # Get total count first
        total_query = select(func.count(OHLCVBarModel.id)).where(
            and_(
                OHLCVBarModel.market_id.in_(market_ids),
                OHLCVBarModel.timestamp >= START_DATE,
                OHLCVBarModel.timestamp <= END_DATE,
                OHLCVBarModel.timeframe == TIMEFRAME,
            )
        )
        total_count = session.execute(total_query).scalar()

        logger.info("ohlcv_total_count", total=total_count)

        # Stream in batches
        with open(output_file, "w") as f:
            offset = 0
            while offset < total_count:
                query = (
                    select(OHLCVBarModel)
                    .where(
                        and_(
                            OHLCVBarModel.market_id.in_(market_ids),
                            OHLCVBarModel.timestamp >= START_DATE,
                            OHLCVBarModel.timestamp <= END_DATE,
                            OHLCVBarModel.timeframe == TIMEFRAME,
                        )
                    )
                    .order_by(OHLCVBarModel.market_id, OHLCVBarModel.timestamp)
                    .limit(BATCH_SIZE)
                    .offset(offset)
                )

                bars = session.execute(query).scalars().all()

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

                offset += BATCH_SIZE
                if offset % 50000 == 0 or offset >= total_count:
                    logger.info(
                        "ohlcv_progress",
                        extracted=min(offset, total_count),
                        total=total_count,
                        percent=f"{min(offset, total_count) / total_count * 100:.1f}%",
                    )

        logger.info("ohlcv_bars_extracted", count=total_count, file=str(output_file))
        return total_count


def main():
    parser = argparse.ArgumentParser(description="Extract Q4 2024 data for Railway upload")
    parser.add_argument(
        "--compress", action="store_true", help="Compress output files with gzip"
    )
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    db = get_database()  # Use local database

    print("=" * 80)
    print("Q4 2024 DATA EXTRACTION")
    print("=" * 80)
    print(f"Date Range: {START_DATE.date()} to {END_DATE.date()}")
    print(f"Timeframe: {TIMEFRAME}")
    print(f"Min Bars per Market: {MIN_BARS_PER_MARKET}")
    print(f"Output Directory: {OUTPUT_DIR}")
    print()

    # Step 1: Extract markets
    print("Step 1/3: Extracting markets with Q4 2024 data...")
    markets_file = OUTPUT_DIR / "markets.jsonl"
    market_count, market_ids = extract_markets(db, markets_file)
    print(f"   ✓ Extracted {market_count:,} markets → {markets_file}")
    print()

    # Step 2: Extract outcomes
    print("Step 2/3: Extracting outcomes for selected markets...")
    outcomes_file = OUTPUT_DIR / "outcomes.jsonl"
    outcome_count, outcome_ids = extract_outcomes(db, market_ids, outcomes_file)
    print(f"   ✓ Extracted {outcome_count:,} outcomes → {outcomes_file}")
    print()

    # Step 3: Extract OHLCV bars
    print("Step 3/3: Extracting OHLCV bars (this may take several minutes)...")
    ohlcv_file = OUTPUT_DIR / "ohlcv_bars.jsonl"
    bar_count = extract_ohlcv_bars(db, market_ids, ohlcv_file)
    print(f"   ✓ Extracted {bar_count:,} bars → {ohlcv_file}")
    print()

    # Write metadata
    metadata = {
        "extraction_date": datetime.now(timezone.utc).isoformat(),
        "date_range": {
            "start": START_DATE.isoformat(),
            "end": END_DATE.isoformat(),
        },
        "counts": {
            "markets": market_count,
            "outcomes": outcome_count,
            "ohlcv_bars": bar_count,
        },
        "timeframe": TIMEFRAME,
        "min_bars_per_market": MIN_BARS_PER_MARKET,
    }

    metadata_file = OUTPUT_DIR / "metadata.json"
    with open(metadata_file, "w") as f:
        json.dump(metadata, f, indent=2)

    print("=" * 80)
    print("EXTRACTION COMPLETE")
    print("=" * 80)
    print(f"Markets: {market_count:,}")
    print(f"Outcomes: {outcome_count:,}")
    print(f"OHLCV Bars: {bar_count:,}")
    print()
    print(f"Files written to: {OUTPUT_DIR}/")
    print(f"  - markets.jsonl ({markets_file.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"  - outcomes.jsonl ({outcomes_file.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"  - ohlcv_bars.jsonl ({ohlcv_file.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"  - metadata.json")
    print()

    if args.compress:
        print("Compressing files...")
        import gzip
        import shutil

        for file in [markets_file, outcomes_file, ohlcv_file]:
            with open(file, "rb") as f_in:
                with gzip.open(f"{file}.gz", "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)
            print(
                f"   ✓ {file.name}.gz ({Path(f'{file}.gz').stat().st_size / 1024 / 1024:.1f} MB)"
            )
        print()

    print("Next step: Upload to Railway using scripts/railway/upload_q4_2024_data.py")


if __name__ == "__main__":
    main()
