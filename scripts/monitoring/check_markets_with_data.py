#!/usr/bin/env python3
"""
Check which markets have historical price data available.

Tests markets to see which ones have historical data in the CLOB API.
"""

from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta, timezone

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket import CLOBClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository

setup_logging()
logger = get_logger(__name__)


def check_markets_with_data(
    limit: int = 50,
    days: int = 7,
    timeframe: str = "1h",
    rate_limit_delay: float = 0.3,
) -> dict:
    """Check which markets have historical data available.

    Args:
        limit: Maximum number of markets to check.
        days: Number of days to look back.
        timeframe: Timeframe to check ('1m', '5m', '1h', '1d').
        rate_limit_delay: Delay between API calls.

    Returns:
        Dictionary with markets_with_data and markets_without_data lists.
    """
    database = get_database()
    clob_client = CLOBClient()

    # Get markets and extract data within session
    market_data: list[tuple[str, str, list[tuple[str, str]]]] = []  # (market_id, question, [(outcome_id, clob_token_id)])
    
    with database.session() as session:
        m_repo = MarketRepository(session)
        o_repo = OutcomeRepository(session)
        markets = m_repo.list_open(limit=limit)
        
        for market in markets:
            market_id = market.id
            question = market.question[:60] if market.question else "N/A"
            
            outcomes = o_repo.get_by_market(market_id)
            outcome_data = []
            for outcome in outcomes:
                if outcome.clob_token_id:
                    outcome_data.append((outcome.id, outcome.clob_token_id))
            
            if outcome_data:
                market_data.append((market_id, question, outcome_data))

    print(f"\n🔍 Checking {len(market_data)} markets for historical data availability...")
    print(f"   Timeframe: {timeframe}, Days: {days}\n")

    markets_with_data: list[tuple[str, str, int]] = []  # (market_id, question, bar_count)
    markets_without_data: list[tuple[str, str]] = []  # (market_id, question)

    for i, (market_id, question, outcomes) in enumerate(market_data, 1):
        if not outcomes:
            continue

        # Check first outcome
        outcome_id, clob_token_id = outcomes[0]

        try:
            # Try to fetch historical data
            end_ts = int(datetime.now(timezone.utc).timestamp())
            start_ts = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())

            history = clob_client.get_price_history(
                token_id=clob_token_id,
                market_id=market_id,
                start_ts=start_ts,
                end_ts=end_ts,
                interval=timeframe,
            )

            if history and len(history) > 0:
                markets_with_data.append((market_id, question, len(history)))
                print(f"[{i}/{len(market_data)}] ✓ {market_id}: {len(history)} bars")
            else:
                markets_without_data.append((market_id, question))
                print(f"[{i}/{len(market_data)}] ✗ {market_id}: No data")

        except Exception as e:
            error_msg = str(e)[:80]
            markets_without_data.append((market_id, question))
            if "interval is too long" not in error_msg.lower():
                print(f"[{i}/{len(market_data)}] ✗ {market_id}: Error - {error_msg}")

        time.sleep(rate_limit_delay)

    return {
        "markets_with_data": markets_with_data,
        "markets_without_data": markets_without_data,
    }


def main() -> None:
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Check which markets have historical data")
    parser.add_argument("--limit", type=int, default=50, help="Maximum markets to check")
    parser.add_argument("--days", type=int, default=7, help="Days to look back")
    parser.add_argument("--timeframe", type=str, default="1h", choices=["1m", "5m", "1h", "1d"], help="Timeframe to check")
    parser.add_argument("--rate-limit-delay", type=float, default=0.3, help="Delay between API calls")

    args = parser.parse_args()

    results = check_markets_with_data(
        limit=args.limit,
        days=args.days,
        timeframe=args.timeframe,
        rate_limit_delay=args.rate_limit_delay,
    )

    print("\n" + "=" * 70)
    print("MARKETS WITH HISTORICAL DATA")
    print("=" * 70)
    print(f"\n✅ Markets WITH data: {len(results['markets_with_data'])}")
    print(f"❌ Markets WITHOUT data: {len(results['markets_without_data'])}")

    if results["markets_with_data"]:
        print(f"\n📊 Markets with data (showing first 20):")
        for market_id, question, bar_count in results["markets_with_data"][:20]:
            print(f"   {market_id}: {bar_count} bars - {question}...")

    if results["markets_without_data"]:
        print(f"\n⚠️  Markets without data (showing first 10):")
        for market_id, question in results["markets_without_data"][:10]:
            print(f"   {market_id}: {question}...")

    print("\n" + "=" * 70 + "\n")


if __name__ == "__main__":
    main()
