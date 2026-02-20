#!/usr/bin/env python3
"""
Multi-Source Historical Market Discovery

Discovers historical markets from multiple sources:
- Gamma API (resolved markets, by category/date)
- CLOB /markets (historical archive 2021-2024)
- Trades API (markets with trading activity)

Connects data using identifiers and deduplicates across sources.

Usage:
    # Discover 10,000 markets from all sources
    python scripts/discover_historical_markets.py --target-count 10000
    
    # Discover only from Gamma API
    python scripts/discover_historical_markets.py --gamma-only --target-count 5000
    
    # Discover from CLOB /markets archive
    python scripts/discover_historical_markets.py --clob-only --target-count 3000
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.ingestion import MarketDiscoveryService
from polytrader.data.polymarket import CLOBClient, DataClient, GammaClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.data.storage.identifier_mapper import IdentifierMapper
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class HistoricalMarketDiscovery:
    """Discover historical markets from multiple sources."""
    
    def __init__(self):
        self.database = get_database()
        self.gamma_client = GammaClient()
        self.clob_client = CLOBClient()
        self.data_client = DataClient()
        self.discovery_service = MarketDiscoveryService()
        self.identifier_mapper = IdentifierMapper(database=self.database)
        
        self.stats = {
            "gamma_discovered": 0,
            "clob_discovered": 0,
            "trades_discovered": 0,
            "total_unique": 0,
            "synced": 0,
            "skipped": 0,
            "errors": [],
        }
    
    def discover_from_gamma(
        self,
        status: str = "resolved",
        limit: Optional[int] = None,
        categories: Optional[List[str]] = None,
        min_volume: Optional[float] = None,
        date_range: Optional[tuple[datetime, datetime]] = None,
    ) -> List[Dict]:
        """Discover markets from Gamma API.
        
        Args:
            status: Market status ('open', 'closed', 'resolved').
            limit: Maximum number of markets to discover.
            categories: List of category slugs to filter by.
            min_volume: Minimum volume threshold.
            date_range: Tuple of (start_date, end_date) for filtering.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        logger.info(
            "discovering_from_gamma",
            status=status,
            limit=limit,
            categories=categories,
            min_volume=min_volume,
        )
        
        markets = []
        offset = 0
        batch_size = 100
        
        while True:
            if limit and len(markets) >= limit:
                break
            
            # Fetch batch from Gamma API
            try:
                batch = self.gamma_client.get_markets(
                    status=status,
                    limit=batch_size,
                    offset=offset,
                )
                
                if not batch:
                    break
                
                # Debug: log batch type
                if offset == 0:
                    logger.debug("gamma_batch_sample", batch_type=type(batch).__name__, first_item_type=type(batch[0]).__name__ if batch else None)
                
                # Process each market
                for market_data in batch:
                    # Skip if not a dictionary
                    if not isinstance(market_data, dict):
                        logger.debug("gamma_skipping_non_dict", item_type=type(market_data).__name__, item_value=str(market_data)[:100])
                        continue
                    
                    market_id = market_data.get("id") or market_data.get("event_id")
                    if not market_id:
                        continue
                    
                    # Apply filters
                    if min_volume:
                        volume = market_data.get("volume_total", 0) or 0
                        if volume < min_volume:
                            continue
                    
                    if date_range:
                        created_at = market_data.get("created_at")
                        if created_at:
                            try:
                                created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                                if not (date_range[0] <= created_dt.replace(tzinfo=None) <= date_range[1]):
                                    continue
                            except:
                                pass
                    
                    # Extract outcomes and token IDs
                    # Note: outcomes and clobTokenIds may be JSON strings
                    import json
                    outcomes_data = market_data.get("outcomes", [])
                    if isinstance(outcomes_data, str):
                        try:
                            outcomes_data = json.loads(outcomes_data)
                        except:
                            outcomes_data = []
                    
                    clob_token_ids_raw = market_data.get("clobTokenIds") or market_data.get("clob_token_ids", [])
                    if isinstance(clob_token_ids_raw, str):
                        try:
                            clob_token_ids = json.loads(clob_token_ids_raw)
                        except:
                            clob_token_ids = []
                    else:
                        clob_token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                    
                    # Use clobTokenIds directly if available, otherwise try to extract from outcomes
                    token_ids = clob_token_ids.copy() if clob_token_ids else []
                    
                    # Fallback: try to extract from outcomes if we don't have token IDs
                    if not token_ids and isinstance(outcomes_data, list):
                        for outcome in outcomes_data:
                            if isinstance(outcome, dict):
                                token_id = outcome.get("clobTokenId") or outcome.get("clob_token_id")
                                if token_id:
                                    token_ids.append(token_id)
                    
                    # Extract conditionId - this is different from market_id (numeric)
                    gamma_condition_id = market_data.get("conditionId") or market_data.get("condition_id")
                    markets.append({
                        "source": "gamma",
                        "market_id": str(market_id),  # Numeric ID from Gamma API
                        "condition_id": gamma_condition_id,  # 0x... address for OHLCV matching
                        "token_ids": token_ids,
                        "market_data": market_data,
                    })
                
                offset += len(batch)
                
                if len(batch) < batch_size:
                    break
                
                time.sleep(0.1)  # Rate limiting
                
            except Exception as e:
                logger.error("gamma_discovery_error", error=str(e), offset=offset)
                break
        
        self.stats["gamma_discovered"] = len(markets)
        logger.info("gamma_discovery_complete", count=len(markets))
        return markets
    
    def discover_from_clob_markets(
        self,
        limit: Optional[int] = None,
        date_range: Optional[tuple[datetime, datetime]] = None,
    ) -> List[Dict]:
        """Discover markets from CLOB /markets endpoint (historical archive).
        
        Args:
            limit: Maximum number of markets to discover.
            date_range: Tuple of (start_date, end_date) for filtering.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        logger.info(
            "discovering_from_clob_markets",
            limit=limit,
            date_range=date_range,
        )
        
        markets = []
        cursor = None
        batch_size = 100
        max_iterations = 1000  # Prevent infinite loops
        iteration = 0
        seen_condition_ids = set()  # Track duplicates
        
        while iteration < max_iterations:
            if limit and len(markets) >= limit:
                break
            
            iteration += 1
            
            try:
                # CLOB /markets endpoint with pagination
                params = {"limit": batch_size}
                if cursor:
                    params["cursor"] = cursor
                
                response = self.clob_client.client.get(
                    f"{self.clob_client.base_url}/markets",
                    params=params,
                )
                
                if response.status_code != 200:
                    logger.warning("clob_markets_failed", status=response.status_code)
                    break
                
                data = response.json()
                market_list = data.get("data", [])
                
                if not market_list:
                    logger.info("clob_no_more_markets", iteration=iteration)
                    break
                
                # Track new markets in this batch
                new_markets_in_batch = 0
                
                # Process each market
                for market_data in market_list:
                    condition_id = market_data.get("condition_id") or market_data.get("conditionId")
                    if not condition_id:
                        continue
                    
                    # Skip duplicates
                    if condition_id in seen_condition_ids:
                        continue
                    seen_condition_ids.add(condition_id)
                    
                    # Apply date filter if provided
                    if date_range:
                        end_date_iso = market_data.get("end_date_iso") or market_data.get("endDateIso")
                        if end_date_iso:
                            try:
                                end_dt = datetime.fromisoformat(end_date_iso.replace("Z", "+00:00"))
                                if not (date_range[0] <= end_dt.replace(tzinfo=None) <= date_range[1]):
                                    continue
                            except:
                                pass
                    
                    # Extract token IDs from tokens
                    tokens = market_data.get("tokens", [])
                    token_ids = []
                    for token in tokens:
                        token_id = token.get("token_id") or token.get("tokenId")
                        if token_id:
                            token_ids.append(token_id)
                    
                    # Extract question/slug for later API lookup
                    question = market_data.get("question") or market_data.get("title")
                    # Note: CLOB API doesn't return numeric market ID
                    # We'll need to look it up from Gamma API by slug during sync
                    markets.append({
                        "source": "clob",
                        "market_id": None,  # Will be resolved during sync
                        "condition_id": condition_id,
                        "token_ids": token_ids,
                        "market_data": market_data,
                    })
                    new_markets_in_batch += 1
                
                # Check if we got new markets
                if new_markets_in_batch == 0:
                    logger.info("clob_no_new_markets", iteration=iteration, cursor=cursor)
                    break
                
                # Get next cursor
                next_cursor = data.get("next_cursor") or data.get("nextCursor")
                
                # Check if cursor changed
                if next_cursor == cursor:
                    logger.info("clob_cursor_unchanged", iteration=iteration, cursor=cursor)
                    break
                
                cursor = next_cursor
                if not cursor:
                    logger.info("clob_no_more_cursor", iteration=iteration)
                    break
                
                # Log progress
                if iteration % 10 == 0:
                    logger.info("clob_discovery_progress", iteration=iteration, markets=len(markets), cursor=cursor[:20] if cursor else None)
                
                time.sleep(0.1)  # Rate limiting
                
            except Exception as e:
                logger.error("clob_discovery_error", error=str(e), iteration=iteration)
                break
        
        self.stats["clob_discovered"] = len(markets)
        logger.info("clob_discovery_complete", count=len(markets))
        return markets
    
    def discover_from_trades(
        self,
        limit: Optional[int] = None,
        min_trades: int = 10,
    ) -> List[Dict]:
        """Discover markets from trades API.
        
        Parses trades to extract markets with trading activity.
        
        Args:
            limit: Maximum number of markets to discover.
            min_trades: Minimum number of trades to consider a market active.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        logger.info(
            "discovering_from_trades",
            limit=limit,
            min_trades=min_trades,
        )
        
        # Track markets by condition_id
        market_trades: Dict[str, Dict] = {}
        offset = 0
        max_trades_to_fetch = 50000  # Reasonable limit
        
        while offset < max_trades_to_fetch:
            if limit and len(market_trades) >= limit:
                break
            
            try:
                trades = self.data_client.get_trades(limit=1000, offset=offset)
                
                if not trades:
                    break
                
                # Process trades
                for trade in trades:
                    condition_id = trade.get("conditionId")
                    asset_id = trade.get("asset") or trade.get("token_id")
                    
                    if not condition_id:
                        continue
                    
                    if condition_id not in market_trades:
                        market_trades[condition_id] = {
                            "condition_id": condition_id,
                            "market_id": condition_id,  # Use condition_id as market_id
                            "token_ids": set(),
                            "trade_count": 0,
                            "sample_trade": trade,
                        }
                    
                    market_trades[condition_id]["trade_count"] += 1
                    if asset_id:
                        market_trades[condition_id]["token_ids"].add(asset_id)
                
                offset += len(trades)
                
                if len(trades) < 1000:
                    break
                
                time.sleep(0.1)  # Rate limiting
                
            except Exception as e:
                logger.error("trades_discovery_error", error=str(e), offset=offset)
                break
        
        # Filter by min_trades and convert to list
        markets = []
        for condition_id, market_info in market_trades.items():
            if market_info["trade_count"] >= min_trades:
                markets.append({
                    "source": "trades",
                    "market_id": market_info["market_id"],
                    "condition_id": condition_id,
                    "token_ids": list(market_info["token_ids"]),
                    "trade_count": market_info["trade_count"],
                    "market_data": market_info.get("sample_trade", {}),
                })
        
        self.stats["trades_discovered"] = len(markets)
        logger.info("trades_discovery_complete", count=len(markets))
        return markets
    
    def deduplicate_markets(self, markets_from_sources: List[List[Dict]]) -> List[Dict]:
        """Deduplicate markets across sources.
        
        Args:
            markets_from_sources: List of market lists from different sources.
            
        Returns:
            Deduplicated list of markets.
        """
        seen_market_ids: Set[str] = set()
        seen_condition_ids: Set[str] = set()
        unique_markets = []
        
        for source_markets in markets_from_sources:
            for market in source_markets:
                market_id = market.get("market_id")
                condition_id = market.get("condition_id")
                
                # Check if we've seen this market
                if market_id in seen_market_ids or condition_id in seen_condition_ids:
                    continue
                
                seen_market_ids.add(market_id)
                if condition_id:
                    seen_condition_ids.add(condition_id)
                
                unique_markets.append(market)
        
        self.stats["total_unique"] = len(unique_markets)
        logger.info("deduplication_complete", unique_count=len(unique_markets))
        return unique_markets
    
    def sync_markets_to_database(self, markets: List[Dict]) -> int:
        """Sync discovered markets to database.
        
        Args:
            markets: List of market dictionaries.
            
        Returns:
            Number of markets synced.
        """
        logger.info("syncing_markets_to_database", count=len(markets))
        
        synced = 0
        skipped = 0
        
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            for market_info in markets:
                market_id = market_info["market_id"]
                condition_id = market_info.get("condition_id", market_id)
                token_ids = market_info.get("token_ids", [])
                market_data = market_info.get("market_data", {})
                
                # Check if already exists
                existing = market_repo.get(market_id)
                if existing:
                    skipped += 1
                    # Update token IDs if needed
                    if token_ids:
                        self.identifier_mapper.store_mapping(
                            condition_id=condition_id,
                            market_id=market_id,
                            token_ids=token_ids,
                        )
                    continue
                
                try:
                    # Parse market from Gamma API data if available
                    if market_info["source"] == "gamma" and market_data:
                        market = self.gamma_client.parse_market(market_data)
                        market_repo.get_or_create(market)
                        
                        # Sync outcomes
                        # Parse outcomes if it's a JSON string
                        import json
                        outcomes_data = market_data.get("outcomes", [])
                        if isinstance(outcomes_data, str):
                            try:
                                outcomes_data = json.loads(outcomes_data)
                            except:
                                outcomes_data = []
                        
                        # Use get_market_outcomes if outcomes parsing fails
                        if not outcomes_data or not isinstance(outcomes_data, list):
                            outcomes_data = self.gamma_client.get_market_outcomes(market_id)
                        
                        for outcome_data in outcomes_data:
                            if isinstance(outcome_data, dict):
                                outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                                outcome_repo.get_or_create(outcome)
                        
                        synced += 1
                    else:
                        # For CLOB/trades sources, we need to fetch from Gamma API
                        # to get complete market data. market_id may be None or a conditionId.
                        try:
                            # Try to get numeric ID - first check if market_id is already numeric
                            numeric_id = market_id
                            if not numeric_id or str(numeric_id).startswith("0x"):
                                # Need to look up by slug or conditionId
                                slug = market_data.get("slug") or market_data.get("question_slug")
                                if slug:
                                    api_data = self.gamma_client.get_market_by_slug(slug, use_cache=False)
                                    if api_data:
                                        numeric_id = str(api_data.get("id"))
                                        if numeric_id.startswith("0x"):
                                            numeric_id = None
                                        market_data = api_data  # Use fresh API data

                            if not numeric_id or str(numeric_id).startswith("0x"):
                                # Could not resolve to numeric ID, skip
                                logger.debug(
                                    "market_no_numeric_id",
                                    condition_id=condition_id[:20] if condition_id else None,
                                    slug=market_data.get("slug"),
                                )
                                skipped += 1
                                continue

                            # Check if already exists with numeric ID
                            existing = market_repo.get(numeric_id)
                            if existing:
                                skipped += 1
                                continue

                            # Fetch full market data from Gamma API
                            full_market_data = self.gamma_client.get_market(numeric_id)
                            if full_market_data:
                                market = self.gamma_client.parse_market(full_market_data)
                                market_repo.get_or_create(market)

                                # Sync outcomes
                                outcomes_data = self.gamma_client.get_market_outcomes(numeric_id)
                                for outcome_data in outcomes_data:
                                    outcome = self.gamma_client.parse_outcome(outcome_data, numeric_id)
                                    outcome_repo.get_or_create(outcome)

                                # Update market_id for identifier mapping
                                market_id = numeric_id
                                synced += 1
                        except Exception as e:
                            logger.warning(
                                "market_fetch_failed",
                                market_id=market_id,
                                condition_id=condition_id[:20] if condition_id else None,
                                error=str(e),
                            )
                            skipped += 1
                    
                    # Store identifier mappings
                    if token_ids:
                        self.identifier_mapper.store_mapping(
                            condition_id=condition_id,
                            market_id=market_id,
                            token_ids=token_ids,
                        )
                    
                except Exception as e:
                    logger.error(
                        "market_sync_failed",
                        market_id=market_id,
                        error=str(e),
                        exc_info=True,
                    )
                    skipped += 1
        
        self.stats["synced"] = synced
        self.stats["skipped"] = skipped
        logger.info("sync_complete", synced=synced, skipped=skipped)
        return synced
    
    def discover_all_sources(
        self,
        target_count: int = 10000,
        gamma_only: bool = False,
        clob_only: bool = False,
        trades_only: bool = False,
        categories: Optional[List[str]] = None,
        min_volume: Optional[float] = None,
    ) -> Dict:
        """Discover markets from all sources.
        
        Args:
            target_count: Target number of unique markets to discover.
            gamma_only: Only use Gamma API.
            clob_only: Only use CLOB /markets.
            trades_only: Only use Trades API.
            categories: Filter by categories (Gamma API only).
            min_volume: Minimum volume threshold.
            
        Returns:
            Statistics dictionary.
        """
        logger.info(
            "discovering_from_all_sources",
            target_count=target_count,
            gamma_only=gamma_only,
            clob_only=clob_only,
            trades_only=trades_only,
        )
        
        all_markets = []
        
        # Discover from Gamma API
        if not clob_only and not trades_only:
            gamma_markets = self.discover_from_gamma(
                status="resolved",
                limit=target_count if gamma_only else None,
                categories=categories,
                min_volume=min_volume,
            )
            all_markets.append(gamma_markets)
        
        # Discover from CLOB /markets
        if not gamma_only and not trades_only:
            clob_markets = self.discover_from_clob_markets(
                limit=target_count if clob_only else None,
            )
            all_markets.append(clob_markets)
        
        # Discover from Trades API
        if not gamma_only and not clob_only:
            trades_markets = self.discover_from_trades(
                limit=target_count if trades_only else None,
            )
            all_markets.append(trades_markets)
        
        # Deduplicate
        unique_markets = self.deduplicate_markets(all_markets)
        
        # Limit to target count
        if len(unique_markets) > target_count:
            unique_markets = unique_markets[:target_count]
        
        # Sync to database
        synced = self.sync_markets_to_database(unique_markets)
        
        return {
            **self.stats,
            "final_count": len(unique_markets),
            "synced": synced,
        }


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover historical markets from multiple sources"
    )
    parser.add_argument(
        "--target-count",
        type=int,
        default=10000,
        help="Target number of markets to discover (default: 10000)",
    )
    parser.add_argument(
        "--gamma-only",
        action="store_true",
        help="Only discover from Gamma API",
    )
    parser.add_argument(
        "--clob-only",
        action="store_true",
        help="Only discover from CLOB /markets",
    )
    parser.add_argument(
        "--trades-only",
        action="store_true",
        help="Only discover from Trades API",
    )
    parser.add_argument(
        "--categories",
        type=str,
        nargs="+",
        help="Category slugs to filter by (Gamma API only)",
    )
    parser.add_argument(
        "--min-volume",
        type=float,
        help="Minimum volume threshold",
    )
    
    args = parser.parse_args()
    
    discovery = HistoricalMarketDiscovery()
    
    try:
        results = discovery.discover_all_sources(
            target_count=args.target_count,
            gamma_only=args.gamma_only,
            clob_only=args.clob_only,
            trades_only=args.trades_only,
            categories=args.categories,
            min_volume=args.min_volume,
        )
        
        print("\n" + "=" * 60)
        print("HISTORICAL MARKET DISCOVERY RESULTS")
        print("=" * 60)
        print(f"Gamma API: {results['gamma_discovered']:,} markets")
        print(f"CLOB /markets: {results['clob_discovered']:,} markets")
        print(f"Trades API: {results['trades_discovered']:,} markets")
        print(f"Total Unique: {results['total_unique']:,} markets")
        print(f"Synced to Database: {results['synced']:,} markets")
        print(f"Skipped (already exist): {results['skipped']:,} markets")
        print("=" * 60 + "\n")
        
    finally:
        discovery.gamma_client.close()
        discovery.clob_client.close()
        discovery.data_client.close()


if __name__ == "__main__":
    main()
