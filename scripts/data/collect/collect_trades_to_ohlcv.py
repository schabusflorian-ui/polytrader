#!/usr/bin/env python3
"""
Collect historical trades from Data API and build OHLCV bars.

This script fetches trade data from the Data API /trades endpoint and
constructs OHLCV (Open, High, Low, Close, Volume) bars for each market.

Usage:
    # Collect trades and build 5-minute bars
    python scripts/collect_trades_to_ohlcv.py --interval 5m --trades 10000
    
    # Collect continuously
    python scripts/collect_trades_to_ohlcv.py --continuous --interval 1m
    
    # Save to database
    python scripts/collect_trades_to_ohlcv.py --save-db --interval 5m --trades 50000
"""

import argparse
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.core.types import Timeframe
from polytrader.data.storage import get_database, OHLCVBarRepository, MarketRepository, OutcomeRepository

logger = get_logger(__name__)


class TradeCollector:
    """Collects trades and builds OHLCV bars."""

    def __init__(self, base_url: str = "https://data-api.polymarket.com"):
        """Initialize trade collector.

        Args:
            base_url: Data API base URL.
        """
        self.base_url = base_url
        self.client = httpx.Client(timeout=30)

    def fetch_trades(
        self, limit: int = 1000, offset: int = 0
    ) -> List[Dict]:
        """Fetch trades from Data API.

        Args:
            limit: Maximum number of trades to fetch.
            offset: Pagination offset.

        Returns:
            List of trade dictionaries.
        """
        params = {"limit": limit}
        if offset > 0:
            params["offset"] = offset

        try:
            response = self.client.get(f"{self.base_url}/trades", params=params)

            if response.status_code == 200:
                trades = response.json()
                logger.info(
                    "trades_fetched",
                    count=len(trades),
                    offset=offset,
                )
                return trades
            else:
                logger.error(
                    "fetch_failed",
                    status=response.status_code,
                    text=response.text[:200],
                )
                return []

        except Exception as e:
            logger.error("fetch_error", error=str(e))
            return []

    def fetch_trades_paginated(
        self, total_trades: int, batch_size: int = 1000
    ) -> List[Dict]:
        """Fetch trades with pagination.

        Args:
            total_trades: Total number of trades to fetch.
            batch_size: Trades per request.

        Returns:
            List of all fetched trades.
        """
        all_trades = []
        offset = 0

        while len(all_trades) < total_trades:
            limit = min(batch_size, total_trades - len(all_trades))
            trades = self.fetch_trades(limit=limit, offset=offset)

            if not trades:
                break

            all_trades.extend(trades)
            offset += len(trades)

            print(f"Fetched {len(all_trades)} trades...")

            time.sleep(0.2)  # Rate limiting

        return all_trades

    def build_ohlcv_bars(
        self, trades: List[Dict], interval_minutes: int = 5
    ) -> Dict[str, List[Dict]]:
        """Build OHLCV bars from trades.

        Args:
            trades: List of trade dictionaries.
            interval_minutes: Bar interval in minutes.

        Returns:
            Dictionary mapping conditionId to list of OHLCV bars.
        """
        # Group trades by market and time bucket
        market_bars = defaultdict(lambda: defaultdict(list))

        for trade in trades:
            condition_id = trade["conditionId"]
            timestamp = trade["timestamp"]
            price = float(trade["price"])
            size = float(trade["size"])

            # Calculate time bucket
            bucket_ts = (timestamp // (interval_minutes * 60)) * (interval_minutes * 60)

            market_bars[condition_id][bucket_ts].append({
                "price": price,
                "size": size,
                "timestamp": timestamp,
                "asset": trade["asset"],
            })

        # Build OHLCV bars for each market
        ohlcv_by_market = {}

        for condition_id, buckets in market_bars.items():
            bars = []

            for bucket_ts, bucket_trades in sorted(buckets.items()):
                # Sort trades by timestamp within bucket
                bucket_trades.sort(key=lambda t: t["timestamp"])

                prices = [t["price"] for t in bucket_trades]
                sizes = [t["size"] for t in bucket_trades]

                bar = {
                    "timestamp": bucket_ts,
                    "open": prices[0],
                    "high": max(prices),
                    "low": min(prices),
                    "close": prices[-1],
                    "volume": sum(sizes),
                    "trades": len(bucket_trades),
                }

                bars.append(bar)

            ohlcv_by_market[condition_id] = bars

        return ohlcv_by_market

    def print_summary(self, trades: List[Dict], ohlcv_by_market: Dict):
        """Print collection summary.

        Args:
            trades: List of trades.
            ohlcv_by_market: OHLCV bars by market.
        """
        print(f"\n{'='*70}")
        print("TRADE COLLECTION SUMMARY")
        print(f"{'='*70}")
        print(f"Total Trades: {len(trades):,}")
        print(f"Unique Markets: {len(ohlcv_by_market)}")

        total_bars = sum(len(bars) for bars in ohlcv_by_market.values())
        print(f"Total OHLCV Bars: {total_bars:,}")

        if trades:
            timestamps = [t["timestamp"] for t in trades]
            oldest = datetime.fromtimestamp(min(timestamps))
            newest = datetime.fromtimestamp(max(timestamps))
            duration = (max(timestamps) - min(timestamps)) / 60

            print(f"\nTime Range:")
            print(f"  From: {oldest}")
            print(f"  To: {newest}")
            print(f"  Duration: {duration:.1f} minutes")

        # Show top markets by bar count
        sorted_markets = sorted(
            ohlcv_by_market.items(),
            key=lambda x: len(x[1]),
            reverse=True,
        )

        print(f"\nTop 10 Markets by Bar Count:")
        for i, (condition_id, bars) in enumerate(sorted_markets[:10], 1):
            # Get market title from first trade
            market_trades = [t for t in trades if t["conditionId"] == condition_id]
            title = market_trades[0]["title"][:50] if market_trades else "Unknown"
            print(f"{i:2d}. {condition_id[-20:]}: {len(bars)} bars - {title}")

        print(f"{'='*70}\n")

    def save_to_database(
        self,
        ohlcv_by_market: Dict[str, List[Dict]],
        trades: List[Dict],
        timeframe: Timeframe,
    ):
        """Save OHLCV bars to database.

        Args:
            ohlcv_by_market: OHLCV bars by market condition ID.
            trades: Original trades (for market metadata).
            timeframe: Timeframe enum value.
        """
        database = get_database()

        print(f"\nSaving to database...")

        with database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            # Build lookup: conditionId -> market info from trades
            condition_to_info = {}
            for trade in trades:
                condition_id = trade["conditionId"]
                if condition_id not in condition_to_info:
                    condition_to_info[condition_id] = {
                        "title": trade["title"],
                        "asset": trade["asset"],
                    }

            saved_bars = 0
            skipped_markets = 0
            
            # Build mapping: condition_id (clob_token_id) -> market_id
            print(f"Building condition_id → market_id mapping...")
            condition_to_market = {}
            
            # Import the Outcome model
            from polytrader.data.storage.models import OutcomeModel
            
            for condition_id in ohlcv_by_market.keys():
                # Query outcomes by clob_token_id to find the market
                outcome = session.query(OutcomeModel).filter_by(
                    clob_token_id=condition_id
                ).first()
                
                if outcome:
                    condition_to_market[condition_id] = outcome.market_id
            
            print(f"✓ Mapped {len(condition_to_market)} condition_ids to market_ids")

            for condition_id, bars in ohlcv_by_market.items():
                market_id = condition_to_market.get(condition_id)
                
                if not market_id:
                    skipped_markets += 1
                    continue
                
                # Save all bars for this market
                for bar in bars:
                    try:
                        ohlcv_bar = ohlcv_repo.save_bar(
                            market_id=market_id,
                            timeframe=timeframe,
                            timestamp=datetime.fromtimestamp(bar["timestamp"]),
                            open=Decimal(str(bar["open"])),
                            high=Decimal(str(bar["high"])),
                            low=Decimal(str(bar["low"])),
                            close=Decimal(str(bar["close"])),
                            volume=Decimal(str(bar["volume"])),
                        )
                        saved_bars += 1
                    except Exception as e:
                        logger.warning(
                            "failed_to_save_bar",
                            market_id=market_id,
                            error=str(e)
                        )
            
            session.commit()
            
            print(f"\n✅ Saved {saved_bars} OHLCV bars to database")
            print(f"   Markets with data: {len(condition_to_market)}")
            print(f"   Skipped markets: {skipped_markets} (not in database)")

        return saved_bars


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Collect trades and build OHLCV bars",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Collect 10,000 trades and build 5-minute bars
  python scripts/collect_trades_to_ohlcv.py --trades 10000 --interval 5m
  
  # Collect 50,000 trades for 1-minute bars
  python scripts/collect_trades_to_ohlcv.py --trades 50000 --interval 1m
  
  # Save results to JSON
  python scripts/collect_trades_to_ohlcv.py --trades 20000 --output trades_ohlcv.json
        """,
    )

    parser.add_argument(
        "--trades",
        type=int,
        default=10000,
        help="Number of trades to fetch (default: 10000)",
    )
    parser.add_argument(
        "--interval",
        type=str,
        default="5m",
        choices=["1m", "5m", "15m", "1h"],
        help="OHLCV bar interval (default: 5m)",
    )
    parser.add_argument(
        "--output",
        type=str,
        help="Save results to JSON file",
    )
    parser.add_argument(
        "--save-db",
        action="store_true",
        help="Save bars to database (experimental)",
    )

    args = parser.parse_args()

    # Parse interval
    interval_map = {
        "1m": 1,
        "5m": 5,
        "15m": 15,
        "1h": 60,
    }
    interval_minutes = interval_map[args.interval]

    print(f"\n{'='*70}")
    print("TRADE COLLECTION TO OHLCV")
    print(f"{'='*70}")
    print(f"Source: Data API /trades endpoint")
    print(f"Trades to fetch: {args.trades:,}")
    print(f"Bar interval: {args.interval} ({interval_minutes} minutes)")
    print(f"{'='*70}\n")

    collector = TradeCollector()

    # Fetch trades
    print("Fetching trades...")
    trades = collector.fetch_trades_paginated(total_trades=args.trades)

    if not trades:
        print("No trades fetched!")
        return 1

    print(f"\n✓ Fetched {len(trades):,} trades")

    # Build OHLCV bars
    print(f"\nBuilding {args.interval} OHLCV bars...")
    ohlcv_by_market = collector.build_ohlcv_bars(
        trades, interval_minutes=interval_minutes
    )

    print(f"✓ Built OHLCV bars for {len(ohlcv_by_market)} markets")

    # Print summary
    collector.print_summary(trades, ohlcv_by_market)

    # Save to file if requested
    if args.output:
        output_data = {
            "collection_date": datetime.now(timezone.utc).isoformat(),
            "trades_fetched": len(trades),
            "markets": len(ohlcv_by_market),
            "interval": args.interval,
            "ohlcv_by_market": {
                cid: bars for cid, bars in ohlcv_by_market.items()
            },
        }

        with open(args.output, "w") as f:
            json.dump(output_data, f, indent=2)

        print(f"✓ Results saved to {args.output}")

    # Save to database if requested
    if args.save_db:
        timeframe = Timeframe(args.interval)
        collector.save_to_database(ohlcv_by_market, trades, timeframe)

    print("\n🎉 SUCCESS! Found real trade data and built OHLCV bars!")
    print("\nNext Steps:")
    print("  1. These markets are ACTIVE and have real trades")
    print("  2. We can continuously collect this data")
    print("  3. We can build comprehensive historical datasets")
    print("  4. Agent 01 can start training on this data!")

    return 0


if __name__ == "__main__":
    try:
        exit_code = main()
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nStopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        logger.error("collection_error", error=str(e))
        import traceback

        traceback.print_exc()
        sys.exit(1)
