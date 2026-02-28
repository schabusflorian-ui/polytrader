#!/usr/bin/env python3
"""
Fetch historical price data from Polymarket CLOB API.

This script works even from geo-restricted regions (like Germany) because
it only reads historical data, which is typically allowed.

Usage:
    python scripts/fetch_historical_data.py --market-id <id> --outcome-id <id> [options]
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.polymarket import CLOBClient, GammaClient
from polytrader.data.storage import Database, OHLCVBarRepository, get_database

setup_logging()
logger = get_logger(__name__)


def fetch_price_history(
    token_id: str,
    market_id: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    interval: str = "1h",
) -> list[dict]:
    """Fetch historical price data from CLOB API.

    Args:
        token_id: CLOB token ID.
        start_date: Start date (optional, defaults to 30 days ago).
        end_date: End date (optional, defaults to now).
        interval: Time interval ('1m', '5m', '1h', '1d', 'max').

    Returns:
        List of price history entries.
    """
    clob_client = CLOBClient()

    # Default to last 30 days if not specified
    if end_date is None:
        end_date = datetime.now(timezone.utc)
    if start_date is None:
        start_date = end_date - timedelta(days=30)

    start_ts = int(start_date.timestamp())
    end_ts = int(end_date.timestamp())

    logger.info(
        "fetching_price_history",
        token_id=token_id,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        interval=interval,
    )

    try:
        history = clob_client.get_price_history(
            token_id=token_id,
            market_id=market_id,
            start_ts=start_ts,
            end_ts=end_ts,
            interval=interval,
        )

        logger.info("price_history_fetched", count=len(history))
        return history

    except Exception as e:
        logger.error("price_history_fetch_failed", token_id=token_id, error=str(e))
        raise
    finally:
        clob_client.close()


def convert_to_ohlcv_bars(
    history: list[dict],
    market_id: str,
    outcome_id: str,
    timeframe: Timeframe,
) -> list[OHLCVBar]:
    """Convert price history to OHLCV bars.

    Args:
        history: Price history from API.
        market_id: Market ID.
        outcome_id: Outcome ID.
        timeframe: Bar timeframe.

    Returns:
        List of OHLCV bars.
    """
    if not history:
        return []

    bars = []
    for entry in history:
        timestamp = datetime.fromtimestamp(entry.get("timestamp", 0))
        price = Decimal(str(entry.get("price", 0)))

        # For single price points, use same price for OHLC
        bar = OHLCVBar(
            market_id=market_id,
            outcome_id=outcome_id,
            timestamp=timestamp,
            timeframe=timeframe,
            open=price,
            high=price,
            low=price,
            close=price,
            volume=Decimal("0"),  # Volume not available from price history
        )
        bars.append(bar)

    return bars


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Fetch historical price data from Polymarket")
    parser.add_argument("--market-id", type=str, help="Market ID")
    parser.add_argument("--outcome-id", type=str, help="Outcome ID (CLOB token ID)")
    parser.add_argument("--start-date", type=str, help="Start date (YYYY-MM-DD)")
    parser.add_argument("--end-date", type=str, help="End date (YYYY-MM-DD)")
    parser.add_argument("--interval", type=str, default="1h", choices=["1m", "5m", "1h", "1d", "max"], help="Time interval")
    parser.add_argument("--save-to-db", action="store_true", help="Save to database")
    parser.add_argument("--timeframe", type=str, default="HOUR_1", help="OHLCV bar timeframe")

    args = parser.parse_args()

    # If market-id provided but not outcome-id, fetch from Gamma API
    if args.market_id and not args.outcome_id:
        logger.info("fetching_market_outcomes", market_id=args.market_id)
        gamma_client = GammaClient()
        try:
            outcomes = gamma_client.get_market_outcomes(args.market_id)
            if outcomes:
                # Use first outcome (outcomes is a list of dicts)
                outcome = outcomes[0]
                args.outcome_id = outcome.get("clobTokenId") or outcome.get("clob_token_id")
                if not args.outcome_id:
                    logger.error("no_clob_token_id", market_id=args.market_id, outcome=outcome)
                    return
                logger.info("using_first_outcome", outcome_id=args.outcome_id, outcome_name=outcome.get("name", "unknown"))
            else:
                logger.error("no_outcomes_found", market_id=args.market_id)
                return
        finally:
            gamma_client.close()

    if not args.outcome_id:
        logger.error("outcome_id_required")
        parser.print_help()
        return

    # Parse dates
    start_date = None
    end_date = None
    if args.start_date:
        start_date = datetime.strptime(args.start_date, "%Y-%m-%d")
    if args.end_date:
        end_date = datetime.strptime(args.end_date, "%Y-%m-%d")

    # Fetch price history
    history = fetch_price_history(
        token_id=args.outcome_id,
        market_id=args.market_id,
        start_date=start_date,
        end_date=end_date,
        interval=args.interval,
    )

    if not history:
        logger.warning("no_history_data", outcome_id=args.outcome_id)
        return

    # Convert to OHLCV bars
    timeframe = Timeframe[args.timeframe]
    bars = convert_to_ohlcv_bars(
        history,
        market_id=args.market_id or "",
        outcome_id=args.outcome_id,
        timeframe=timeframe,
    )

    logger.info("converted_to_bars", count=len(bars))

    # Save to database if requested
    if args.save_to_db:
        database = get_database()
        with database.session() as session:
            bar_repo = OHLCVBarRepository(session)
            bar_repo.bulk_create(bars)
            session.commit()

        logger.info("bars_saved_to_database", count=len(bars))
    else:
        # Print sample
        logger.info("sample_bars", count=min(5, len(bars)))
        for bar in bars[:5]:
            logger.info(
                "bar",
                timestamp=bar.timestamp.isoformat(),
                open=str(bar.open),
                high=str(bar.high),
                low=str(bar.low),
                close=str(bar.close),
            )


if __name__ == "__main__":
    main()
