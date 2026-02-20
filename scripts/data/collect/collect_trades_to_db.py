#!/usr/bin/env python3
"""
Enhanced trade collector with database integration.

Collects trades from Data API, syncs markets to database, and saves OHLCV bars.

Usage:
    # Collect and save to database
    python scripts/collect_trades_to_db.py --trades 50000 --interval 5m
    
    # Continuous collection
    python scripts/collect_trades_to_db.py --continuous --interval 5m --batch-size 10000
"""

import argparse
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional

import httpx

sys.path.insert(0, "src")

from polytrader.core.logging import get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType, Outcome
from polytrader.core.types import Timeframe
from polytrader.data.storage import (
    get_database,
    OHLCVBarRepository,
    MarketRepository,
    OutcomeRepository,
)
from polytrader.data.polymarket.gamma_client import GammaClient

logger = get_logger(__name__)


class TradeCollectorDB:
    """Collects trades and saves to database."""

    def __init__(self, base_url: str = "https://data-api.polymarket.com"):
        """Initialize trade collector with database integration.

        Args:
            base_url: Data API base URL.
        """
        self.base_url = base_url
        self.client = httpx.Client(timeout=30)
        self.database = get_database()
        self.gamma_client = GammaClient()

        # Cache: conditionId -> numeric market_id mapping
        self.condition_to_market_id: Dict[str, str] = {}
        self._load_condition_id_cache()

    def _load_condition_id_cache(self) -> None:
        """Load existing conditionId -> market_id mappings from database."""
        with self.database.session() as session:
            from sqlalchemy import text
            result = session.execute(
                text("""
                    SELECT id, condition_id FROM markets
                    WHERE condition_id IS NOT NULL
                    AND id NOT LIKE '0x%'
                """)
            )
            for row in result.fetchall():
                market_id, condition_id = row
                self.condition_to_market_id[condition_id] = market_id

        logger.info("condition_id_cache_loaded", count=len(self.condition_to_market_id))

    def _lookup_market_by_condition_id(self, condition_id: str, slug: Optional[str] = None) -> Optional[str]:
        """Look up numeric market ID for a conditionId.

        First checks local cache, then database, then Gamma API.

        Args:
            condition_id: The conditionId (0x...) to look up.
            slug: Optional slug for API lookup.

        Returns:
            Numeric market ID or None if not found.
        """
        # Check cache first
        if condition_id in self.condition_to_market_id:
            return self.condition_to_market_id[condition_id]

        # Check database by condition_id field
        with self.database.session() as session:
            from sqlalchemy import text
            result = session.execute(
                text("SELECT id FROM markets WHERE condition_id = :cid AND id NOT LIKE '0x%' LIMIT 1"),
                {"cid": condition_id}
            )
            row = result.fetchone()
            if row:
                market_id = row[0]
                self.condition_to_market_id[condition_id] = market_id
                return market_id

        # Try Gamma API lookup by slug
        if slug:
            try:
                market_data = self.gamma_client.get_market_by_slug(slug, use_cache=False)
                if market_data:
                    api_id = market_data.get("id")
                    if api_id and not str(api_id).startswith("0x"):
                        market_id = str(api_id)
                        self.condition_to_market_id[condition_id] = market_id
                        return market_id
            except Exception as e:
                logger.debug("gamma_api_lookup_failed", slug=slug, error=str(e))

        return None

    def fetch_trades(self, limit: int = 1000, offset: int = 0) -> List[Dict]:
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
                logger.info("trades_fetched", count=len(trades), offset=offset)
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

    def sync_markets_from_trades(self, trades: List[Dict]) -> int:
        """Sync markets from trade data to database.

        Looks up numeric market IDs for trades. Only creates new markets
        if we can resolve a proper numeric ID from the Gamma API.

        Args:
            trades: List of trade dictionaries.

        Returns:
            Number of markets synced.
        """
        # Extract unique markets from trades
        markets_data = {}
        for trade in trades:
            condition_id = trade["conditionId"]
            if condition_id not in markets_data:
                markets_data[condition_id] = {
                    "condition_id": condition_id,
                    "title": trade.get("title", "Unknown"),
                    "slug": trade.get("slug"),
                    "outcome": trade.get("outcome", ""),
                    "asset": trade.get("asset", ""),
                }

        logger.info("syncing_markets", count=len(markets_data))

        synced = 0
        skipped = 0

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)

            for condition_id, data in markets_data.items():
                slug = data["slug"]

                # Look up numeric market ID
                market_id = self._lookup_market_by_condition_id(condition_id, slug)

                if market_id:
                    # Found existing market with proper numeric ID
                    self.condition_to_market_id[condition_id] = market_id
                    continue

                # No existing market found - try to get numeric ID from Gamma API
                if slug:
                    try:
                        market_data = self.gamma_client.get_market_by_slug(slug, use_cache=False)
                        if market_data:
                            api_id = market_data.get("id")
                            if api_id and not str(api_id).startswith("0x"):
                                market_id = str(api_id)
                                api_condition_id = market_data.get("conditionId", condition_id)

                                # Check if market already exists by numeric ID
                                existing = market_repo.get(market_id)
                                if existing:
                                    # Market exists, just cache the mapping
                                    self.condition_to_market_id[condition_id] = market_id
                                    continue

                                # Create new market with proper numeric ID
                                market = Market(
                                    id=market_id,
                                    slug=slug,
                                    question=market_data.get("question") or data["title"],
                                    description=market_data.get("description"),
                                    category=market_data.get("category"),
                                    status=MarketStatus.OPEN,
                                    market_type=MarketType.BINARY,
                                    start_date=None,
                                    end_date=None,
                                    resolution_date=None,
                                    resolved_outcome_id=None,
                                    volume_total=Decimal(str(market_data.get("volume", 0) or 0)),
                                    volume_24h=Decimal(str(market_data.get("volume24hr", 0) or 0)),
                                    liquidity=Decimal(str(market_data.get("liquidity", 0) or 0)),
                                    condition_id=api_condition_id,
                                )

                                market_repo.create(market)
                                session.flush()

                                # Create outcome for this asset
                                outcome = Outcome(
                                    id=data["asset"] if data["asset"] else f"{market_id}-outcome-0",
                                    market_id=market_id,
                                    name=data["outcome"],
                                    clob_token_id=data["asset"],
                                    price=Decimal("0"),
                                    resolved_price=None,
                                    is_winning=None,
                                )

                                outcome_repo.create(outcome)
                                session.flush()

                                self.condition_to_market_id[condition_id] = market_id
                                synced += 1
                                logger.info("market_synced", market_id=market_id, title=data["title"][:50])
                                continue

                    except Exception as e:
                        logger.warning("market_lookup_failed", slug=slug, error=str(e))

                # Could not resolve numeric ID - skip this market
                skipped += 1
                logger.debug("market_skipped_no_numeric_id", condition_id=condition_id[:20], slug=slug)

            session.commit()

        logger.info("sync_complete", synced=synced, skipped=skipped, total=len(markets_data))
        return synced

    def build_ohlcv_bars(
        self, trades: List[Dict], interval_minutes: int = 5
    ) -> Dict[str, List[Dict]]:
        """Build OHLCV bars from trades.

        Args:
            trades: List of trade dictionaries.
            interval_minutes: Bar interval in minutes.

        Returns:
            Dictionary mapping market_id to list of OHLCV bars.
        """
        # Group trades by market and time bucket
        market_bars = defaultdict(lambda: defaultdict(list))

        for trade in trades:
            condition_id = trade["conditionId"]
            market_id = self.condition_to_market_id.get(condition_id, condition_id)
            
            timestamp = trade["timestamp"]
            price = float(trade["price"])
            size = float(trade["size"])

            # Calculate time bucket
            bucket_ts = (timestamp // (interval_minutes * 60)) * (interval_minutes * 60)

            market_bars[market_id][bucket_ts].append({
                "price": price,
                "size": size,
                "timestamp": timestamp,
                "asset": trade["asset"],
            })

        # Build OHLCV bars for each market
        ohlcv_by_market = {}

        for market_id, buckets in market_bars.items():
            bars = []

            for bucket_ts, bucket_trades in sorted(buckets.items()):
                # Sort trades by timestamp within bucket
                bucket_trades.sort(key=lambda t: t["timestamp"])

                prices = [t["price"] for t in bucket_trades]
                sizes = [t["size"] for t in bucket_trades]

                bar = {
                    "timestamp": datetime.fromtimestamp(bucket_ts, tz=timezone.utc),
                    "open": Decimal(str(prices[0])),
                    "high": Decimal(str(max(prices))),
                    "low": Decimal(str(min(prices))),
                    "close": Decimal(str(prices[-1])),
                    "volume": Decimal(str(sum(sizes))),
                    "trades": len(bucket_trades),
                }

                bars.append(bar)

            ohlcv_by_market[market_id] = bars

        return ohlcv_by_market

    def save_ohlcv_to_db(
        self,
        ohlcv_by_market: Dict[str, List[Dict]],
        timeframe: Timeframe,
    ) -> int:
        """Save OHLCV bars to database.

        Args:
            ohlcv_by_market: OHLCV bars by market ID.
            timeframe: Timeframe enum value.

        Returns:
            Number of bars saved.
        """
        saved = 0

        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)

            for market_id, bars in ohlcv_by_market.items():
                # Get market and its first outcome
                market = market_repo.get(market_id)
                if not market:
                    logger.warning("market_not_found", market_id=market_id)
                    continue

                outcomes = outcome_repo.get_by_market(market_id)
                if not outcomes:
                    logger.warning("no_outcomes", market_id=market_id)
                    continue

                outcome = outcomes[0]

                # Save each bar
                for bar in bars:
                    # Check if bar already exists (simple check)
                    existing = ohlcv_repo.get_recent(
                        outcome_id=outcome.id,
                        timeframe=timeframe,
                        limit=1,
                    )

                    # Simple duplicate check
                    if existing and existing[0].timestamp == bar["timestamp"]:
                        continue

                    # Create OHLCVBar model
                    ohlcv_bar = OHLCVBar(
                        market_id=market.id,
                        outcome_id=outcome.id,
                        timeframe=timeframe,
                        timestamp=bar["timestamp"],
                        open=bar["open"],
                        high=bar["high"],
                        low=bar["low"],
                        close=bar["close"],
                        volume=bar["volume"],
                    )

                    # Create bar in database
                    ohlcv_repo.create(ohlcv_bar)

                    saved += 1

            session.commit()

        logger.info("ohlcv_saved", bars=saved)
        return saved

    def collect_and_save(
        self,
        num_trades: int,
        interval: str = "5m",
        batch_size: int = 10000,
    ) -> Dict:
        """Collect trades and save to database.

        Args:
            num_trades: Total number of trades to collect.
            interval: OHLCV interval.
            batch_size: Trades per batch.

        Returns:
            Collection statistics.
        """
        interval_map = {"1m": 1, "5m": 5, "15m": 15, "1h": 60}
        interval_minutes = interval_map.get(interval, 5)
        timeframe = Timeframe(interval)

        print(f"\n{'='*70}")
        print("TRADE COLLECTION TO DATABASE")
        print(f"{'='*70}")
        print(f"Trades to collect: {num_trades:,}")
        print(f"Interval: {interval}")
        print(f"Batch size: {batch_size:,}")
        print(f"{'='*70}\n")

        # Fetch trades
        print("Fetching trades...")
        all_trades = []
        offset = 0

        while len(all_trades) < num_trades:
            limit = min(batch_size, num_trades - len(all_trades))
            trades = self.fetch_trades(limit=limit, offset=offset)

            if not trades:
                break

            all_trades.extend(trades)
            offset += len(trades)

            print(f"  Fetched {len(all_trades):,} trades...")

            time.sleep(0.2)  # Rate limiting

        print(f"\n✓ Fetched {len(all_trades):,} trades")

        # Sync markets
        print("\nSyncing markets to database...")
        synced_markets = self.sync_markets_from_trades(all_trades)
        print(f"✓ Synced {synced_markets} new markets")

        # Build OHLCV bars
        print(f"\nBuilding {interval} OHLCV bars...")
        ohlcv_by_market = self.build_ohlcv_bars(all_trades, interval_minutes)
        total_bars = sum(len(bars) for bars in ohlcv_by_market.values())
        print(f"✓ Built {total_bars:,} bars for {len(ohlcv_by_market)} markets")

        # Save to database
        print("\nSaving OHLCV bars to database...")
        saved_bars = self.save_ohlcv_to_db(ohlcv_by_market, timeframe)
        print(f"✓ Saved {saved_bars:,} bars")

        # Statistics
        stats = {
            "trades_fetched": len(all_trades),
            "markets_synced": synced_markets,
            "bars_built": total_bars,
            "bars_saved": saved_bars,
            "unique_markets": len(ohlcv_by_market),
        }

        print(f"\n{'='*70}")
        print("COLLECTION COMPLETE")
        print(f"{'='*70}")
        print(f"Trades: {stats['trades_fetched']:,}")
        print(f"Markets Synced: {stats['markets_synced']}")
        print(f"Unique Markets: {stats['unique_markets']}")
        print(f"Bars Built: {stats['bars_built']:,}")
        print(f"Bars Saved: {stats['bars_saved']:,}")
        print(f"{'='*70}\n")

        return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Collect trades and save to database",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Collect 50,000 trades and save to database
  python scripts/collect_trades_to_db.py --trades 50000 --interval 5m
  
  # Collect 100,000 trades with 1-minute bars
  python scripts/collect_trades_to_db.py --trades 100000 --interval 1m
        """,
    )

    parser.add_argument(
        "--trades",
        type=int,
        default=50000,
        help="Number of trades to fetch (default: 50000)",
    )
    parser.add_argument(
        "--interval",
        type=str,
        default="5m",
        choices=["1m", "5m", "15m", "1h"],
        help="OHLCV bar interval (default: 5m)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10000,
        help="Trades per batch (default: 10000)",
    )

    args = parser.parse_args()

    collector = TradeCollectorDB()

    stats = collector.collect_and_save(
        num_trades=args.trades,
        interval=args.interval,
        batch_size=args.batch_size,
    )

    print("✅ Data successfully collected and saved to database!")
    print("\nDatabase now contains:")
    print(f"  - {stats['unique_markets']} active markets")
    print(f"  - {stats['bars_saved']:,} OHLCV bars")
    print(f"  - Ready for Agent 01 strategies!")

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
