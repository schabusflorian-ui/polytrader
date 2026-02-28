#!/usr/bin/env python3
"""
Extract FULL historical backfill data from local database for Railway upload.

This script extracts ALL data:
- All markets
- All outcomes
- All OHLCV bars

Output Format: JSONL (JSON Lines) for efficient streaming and resumability

Usage:
    python scripts/railway/extract_full_backfill.py
"""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "src"))

import json
from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select, func
from tqdm import tqdm
from polytrader.data.storage.database import Database, get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.logging import setup_logging, get_logger

setup_logging()
logger = get_logger(__name__)

# Configuration
OUTPUT_DIR = Path("data_exports/full_backfill")
BATCH_SIZE = 10000


def extract_markets(db: Database, output_file: Path) -> tuple[int, set[str]]:
    """
    Extract ALL markets.

    Returns: (count, set of market_ids)
    """
    logger.info("extracting_all_markets")

    with db.session() as session:
        # Count total
        total = session.query(func.count(MarketModel.id)).scalar()
        logger.info("markets_total_count", total=total)

        # Stream all markets
        market_ids = set()
        count = 0

        query = select(MarketModel).order_by(MarketModel.id)

        with open(output_file, "w") as f:
            pbar = tqdm(total=total, desc="Extracting markets", unit="rows")

            # Use pagination to avoid memory issues
            offset = 0
            while offset < total:
                batch_query = query.limit(BATCH_SIZE).offset(offset)
                results = session.execute(batch_query).scalars().all()

                for market in results:
                    market_ids.add(market.id)

                    market_dict = {
                        "id": market.id,
                        "slug": market.slug,
                        "question": market.question,
                        "description": market.description,
                        "category": market.category,
                        "status": market.status,
                        "market_type": market.market_type,
                        "start_date": market.start_date.isoformat() if market.start_date else None,
                        "end_date": market.end_date.isoformat() if market.end_date else None,
                        "resolution_date": market.resolution_date.isoformat() if market.resolution_date else None,
                        "resolved_outcome_id": market.resolved_outcome_id,
                        "condition_id": market.condition_id,
                        "volume_total": str(market.volume_total) if market.volume_total else "0",
                        "volume_24h": str(market.volume_24h) if market.volume_24h else "0",
                        "liquidity": str(market.liquidity) if market.liquidity else "0",
                    }

                    f.write(json.dumps(market_dict) + "\n")
                    count += 1

                pbar.update(len(results))
                offset += BATCH_SIZE

            pbar.close()

    logger.info("markets_extracted", count=count, file=str(output_file))
    return count, market_ids


def extract_outcomes(db: Database, output_file: Path) -> tuple[int, set[str]]:
    """
    Extract ALL outcomes.

    Returns: (count, set of outcome_ids)
    """
    logger.info("extracting_all_outcomes")

    with db.session() as session:
        # Count total
        total = session.query(func.count(OutcomeModel.id)).scalar()
        logger.info("outcomes_total_count", total=total)

        outcome_ids = set()
        count = 0

        query = select(OutcomeModel).order_by(OutcomeModel.market_id, OutcomeModel.id)

        with open(output_file, "w") as f:
            pbar = tqdm(total=total, desc="Extracting outcomes", unit="rows")

            offset = 0
            while offset < total:
                batch_query = query.limit(BATCH_SIZE).offset(offset)
                results = session.execute(batch_query).scalars().all()

                for outcome in results:
                    outcome_ids.add(outcome.id)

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
                    count += 1

                pbar.update(len(results))
                offset += BATCH_SIZE

            pbar.close()

    logger.info("outcomes_extracted", count=count, file=str(output_file))
    return count, outcome_ids


def extract_ohlcv_bars(db: Database, output_file: Path) -> int:
    """
    Extract ALL OHLCV bars in batches.
    Stream to file to avoid memory issues.

    Returns: total count
    """
    logger.info("extracting_all_ohlcv_bars")

    with db.session() as session:
        # Get total count first
        total = session.query(func.count(OHLCVBarModel.id)).scalar()
        logger.info("ohlcv_total_count", total=total)

        count = 0

        # Stream in batches ordered by id for consistent pagination
        with open(output_file, "w") as f:
            pbar = tqdm(total=total, desc="Extracting OHLCV bars", unit="rows")

            offset = 0
            while offset < total:
                query = (
                    select(OHLCVBarModel)
                    .order_by(OHLCVBarModel.id)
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
                    count += 1

                pbar.update(len(bars))
                offset += BATCH_SIZE

                # Log progress every 100k rows
                if offset % 100000 == 0:
                    logger.info(
                        "ohlcv_progress",
                        extracted=offset,
                        total=total,
                        percent=f"{offset / total * 100:.1f}%",
                    )

            pbar.close()

    logger.info("ohlcv_bars_extracted", count=count, file=str(output_file))
    return count


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    db = get_database()  # Use local database

    print("=" * 80)
    print("FULL BACKFILL DATA EXTRACTION")
    print("=" * 80)
    print(f"Output Directory: {OUTPUT_DIR}")
    print()

    # Step 1: Extract markets
    print("Step 1/3: Extracting ALL markets...")
    markets_file = OUTPUT_DIR / "markets.jsonl"
    market_count, market_ids = extract_markets(db, markets_file)
    print(f"   Extracted {market_count:,} markets -> {markets_file}")
    print()

    # Step 2: Extract outcomes
    print("Step 2/3: Extracting ALL outcomes...")
    outcomes_file = OUTPUT_DIR / "outcomes.jsonl"
    outcome_count, outcome_ids = extract_outcomes(db, outcomes_file)
    print(f"   Extracted {outcome_count:,} outcomes -> {outcomes_file}")
    print()

    # Step 3: Extract OHLCV bars
    print("Step 3/3: Extracting ALL OHLCV bars (this may take a while)...")
    ohlcv_file = OUTPUT_DIR / "ohlcv_bars.jsonl"
    bar_count = extract_ohlcv_bars(db, ohlcv_file)
    print(f"   Extracted {bar_count:,} bars -> {ohlcv_file}")
    print()

    # Write metadata
    metadata = {
        "extraction_date": datetime.now(timezone.utc).isoformat(),
        "counts": {
            "markets": market_count,
            "outcomes": outcome_count,
            "ohlcv_bars": bar_count,
        },
        "type": "full_backfill",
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
    print("Next step: Upload to Railway using scripts/railway/upload_full_backfill.py")


if __name__ == "__main__":
    main()
