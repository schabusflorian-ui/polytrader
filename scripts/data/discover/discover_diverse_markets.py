#!/usr/bin/env python3
"""
Diverse Market Discovery

Discovers markets with temporal and categorical diversity to reach 50,000 markets.
Ensures we get markets from different time periods and categories.

Usage:
    # Discover diverse markets to reach 50,000 total
    python scripts/discover_diverse_markets.py --target-count 50000 --ensure-diversity
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Set

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket import CLOBClient, DataClient, GammaClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from polytrader.data.storage.identifier_mapper import IdentifierMapper
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class DiverseMarketDiscovery:
    """Discover markets with temporal and categorical diversity."""
    
    def __init__(self):
        self.database = get_database()
        self.gamma_client = GammaClient()
        self.clob_client = CLOBClient()
        self.data_client = DataClient()
        self.identifier_mapper = IdentifierMapper(database=self.database)
        
        self.stats = {
            "discovered": 0,
            "synced": 0,
            "skipped": 0,
            "by_category": defaultdict(int),
            "by_time_period": defaultdict(int),
        }
    
    def get_existing_distribution(self) -> Dict:
        """Get current distribution of markets in database.
        
        Returns:
            Dictionary with current distribution metrics.
        """
        with self.database.session() as session:
            # Get category distribution
            cat_query = text("""
                SELECT category, COUNT(*) as count
                FROM markets
                WHERE category IS NOT NULL
                GROUP BY category
                ORDER BY count DESC
            """)
            category_dist = {
                row[0]: row[1]
                for row in session.execute(cat_query).fetchall()
            }
            
            # Get temporal distribution (by creation year-month)
            time_query = text("""
                SELECT 
                    TO_CHAR(created_at, 'YYYY-MM') as year_month,
                    COUNT(*) as count
                FROM markets
                WHERE created_at IS NOT NULL
                GROUP BY TO_CHAR(created_at, 'YYYY-MM')
                ORDER BY year_month DESC
            """)
            time_dist = {
                row[0]: row[1]
                for row in session.execute(time_query).fetchall()
            }
            
            # Get total count
            total_query = text("SELECT COUNT(*) FROM markets")
            total = session.execute(total_query).scalar()
            
            return {
                "total": total,
                "categories": category_dist,
                "time_periods": time_dist,
            }
    
    def identify_gaps(
        self,
        current_dist: Dict,
        target_count: int = 50000,
    ) -> Dict:
        """Identify gaps in distribution.
        
        Args:
            current_dist: Current distribution dictionary.
            target_count: Target total market count.
            
        Returns:
            Dictionary with gap analysis.
        """
        current_total = current_dist["total"]
        needed = max(0, target_count - current_total)
        
        # Identify underrepresented categories
        category_gaps = {}
        all_categories = set(current_dist["categories"].keys())
        
        # Target: at least 100 markets per category, or proportional to target
        min_per_category = max(100, target_count // 100)  # At least 1% of target
        
        for category in all_categories:
            current = current_dist["categories"].get(category, 0)
            if current < min_per_category:
                category_gaps[category] = min_per_category - current
        
        # Identify underrepresented time periods
        time_gaps = {}
        
        # Target: at least 500 markets per year-month, or proportional
        min_per_period = max(500, target_count // 100)  # At least 1% of target
        
        for period in current_dist["time_periods"].keys():
            current = current_dist["time_periods"].get(period, 0)
            if current < min_per_period:
                time_gaps[period] = min_per_period - current
        
        return {
            "needed_total": needed,
            "category_gaps": category_gaps,
            "time_gaps": time_gaps,
        }
    
    def discover_by_category(
        self,
        category: str,
        limit: int = 1000,
        status: str = "resolved",
    ) -> List[Dict]:
        """Discover markets for a specific category.
        
        Args:
            category: Category slug.
            limit: Maximum markets to discover.
            status: Market status filter.
            
        Returns:
            List of market dictionaries.
        """
        logger.info("discovering_by_category", category=category, limit=limit, status=status)
        
        markets = []
        offset = 0
        batch_size = 100
        
        while len(markets) < limit:
            try:
                batch = self.gamma_client.get_markets(
                    status=status,
                    category=category,
                    limit=batch_size,
                    offset=offset,
                )
                
                if not batch:
                    break
                
                for market_data in batch:
                    if not isinstance(market_data, dict):
                        continue
                    
                    market_id = market_data.get("id") or market_data.get("event_id")
                    if not market_id:
                        continue
                    
                    # Extract token IDs
                    import json
                    clob_token_ids_raw = market_data.get("clobTokenIds") or market_data.get("clob_token_ids", [])
                    if isinstance(clob_token_ids_raw, str):
                        try:
                            token_ids = json.loads(clob_token_ids_raw)
                        except:
                            token_ids = []
                    else:
                        token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                    
                    markets.append({
                        "source": "gamma",
                        "market_id": market_id,
                        "condition_id": market_id,
                        "token_ids": token_ids,
                        "market_data": market_data,
                    })
                
                offset += len(batch)
                
                if len(batch) < batch_size:
                    break
                
                time.sleep(0.1)  # Rate limiting
                
            except Exception as e:
                logger.error("category_discovery_error", category=category, error=str(e))
                break
        
        logger.info("category_discovery_complete", category=category, count=len(markets))
        return markets
    
    def discover_by_time_period(
        self,
        start_date: datetime,
        end_date: datetime,
        limit: int = 1000,
        status: str = "resolved",
    ) -> List[Dict]:
        """Discover markets in a specific time period.
        
        Args:
            start_date: Start date for filtering.
            end_date: End date for filtering.
            limit: Maximum markets to discover.
            status: Market status filter.
            
        Returns:
            List of market dictionaries.
        """
        logger.info(
            "discovering_by_time_period",
            start_date=start_date.isoformat(),
            end_date=end_date.isoformat(),
            limit=limit,
            status=status,
        )
        
        markets = []
        offset = 0
        batch_size = 100
        
        while len(markets) < limit:
            try:
                batch = self.gamma_client.get_markets(
                    status=status,
                    limit=batch_size,
                    offset=offset,
                )
                
                if not batch:
                    break
                
                for market_data in batch:
                    if not isinstance(market_data, dict):
                        continue
                    
                    # Filter by date
                    created_at = market_data.get("created_at")
                    if created_at:
                        try:
                            if isinstance(created_at, str):
                                created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                            else:
                                created_dt = created_at
                            
                            if not (start_date <= created_dt.replace(tzinfo=None) <= end_date):
                                continue
                        except:
                            continue
                    
                    market_id = market_data.get("id") or market_data.get("event_id")
                    if not market_id:
                        continue
                    
                    # Extract token IDs
                    import json
                    clob_token_ids_raw = market_data.get("clobTokenIds") or market_data.get("clob_token_ids", [])
                    if isinstance(clob_token_ids_raw, str):
                        try:
                            token_ids = json.loads(clob_token_ids_raw)
                        except:
                            token_ids = []
                    else:
                        token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                    
                    markets.append({
                        "source": "gamma",
                        "market_id": market_id,
                        "condition_id": market_id,
                        "token_ids": token_ids,
                        "market_data": market_data,
                    })
                
                offset += len(batch)
                
                if len(batch) < batch_size:
                    break
                
                time.sleep(0.1)  # Rate limiting
                
            except Exception as e:
                logger.error("time_period_discovery_error", error=str(e))
                break
        
        logger.info("time_period_discovery_complete", count=len(markets))
        return markets
    
    def sync_markets(self, markets: List[Dict]) -> int:
        """Sync markets to database.
        
        Args:
            markets: List of market dictionaries.
            
        Returns:
            Number of markets synced.
        """
        logger.info("syncing_markets", count=len(markets))
        
        synced = 0
        skipped = 0
        
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            for market_info in markets:
                market_id = market_info["market_id"]
                market_data = market_info.get("market_data", {})
                
                # Check if exists
                existing = market_repo.get(market_id)
                if existing:
                    skipped += 1
                    continue
                
                try:
                    # Parse and save market
                    market = self.gamma_client.parse_market(market_data)
                    market_repo.get_or_create(market)
                    
                    # Sync outcomes
                    import json
                    outcomes_data = market_data.get("outcomes", [])
                    if isinstance(outcomes_data, str):
                        try:
                            outcomes_data = json.loads(outcomes_data)
                        except:
                            outcomes_data = []
                    
                    if not outcomes_data or not isinstance(outcomes_data, list):
                        outcomes_data = self.gamma_client.get_market_outcomes(market_id)
                    
                    for outcome_data in outcomes_data:
                        if isinstance(outcome_data, dict):
                            outcome = self.gamma_client.parse_outcome(outcome_data, market_id)
                            outcome_repo.get_or_create(outcome)
                    
                    # Update stats
                    category = market.category
                    if category:
                        self.stats["by_category"][category] += 1
                    
                    created_at = market.created_at
                    if created_at:
                        period = created_at.strftime("%Y-%m")
                        self.stats["by_time_period"][period] += 1
                    
                    synced += 1
                    
                except Exception as e:
                    logger.error("market_sync_failed", market_id=market_id, error=str(e))
                    skipped += 1
        
        self.stats["synced"] += synced
        self.stats["skipped"] += skipped
        logger.info("sync_complete", synced=synced, skipped=skipped)
        return synced
    
    def discover_diverse_markets(
        self,
        target_count: int = 50000,
        ensure_diversity: bool = True,
        max_runtime_hours: Optional[float] = None,
    ) -> Dict:
        """Discover markets with diversity focus.
        
        Args:
            target_count: Target total market count.
            ensure_diversity: Whether to ensure temporal and categorical diversity.
            max_runtime_hours: Maximum runtime in hours (None = no limit).
            
        Returns:
            Statistics dictionary.
        """
        logger.info("starting_diverse_discovery", target_count=target_count)
        
        # Get current distribution
        current_dist = self.get_existing_distribution()
        logger.info("current_distribution", **current_dist)
        
        # Identify gaps
        gaps = self.identify_gaps(current_dist, target_count)
        logger.info("identified_gaps", **gaps)
        
        all_markets = []
        
        # Discover by category gaps
        if ensure_diversity and gaps["category_gaps"]:
            logger.info("discovering_by_category_gaps", gaps=len(gaps["category_gaps"]))
            for category, needed in list(gaps["category_gaps"].items())[:20]:  # Top 20 categories
                markets = self.discover_by_category(category, limit=needed)
                all_markets.extend(markets)
                self.stats["discovered"] += len(markets)
        
        # Discover by time period gaps
        if ensure_diversity and gaps["time_gaps"]:
            logger.info("discovering_by_time_gaps", gaps=len(gaps["time_gaps"]))
            for period, needed in list(gaps["time_gaps"].items())[:20]:  # Top 20 periods
                try:
                    year, month = period.split("-")
                    start_date = datetime(int(year), int(month), 1)
                    if int(month) == 12:
                        end_date = datetime(int(year) + 1, 1, 1) - timedelta(days=1)
                    else:
                        end_date = datetime(int(year), int(month) + 1, 1) - timedelta(days=1)
                    
                    markets = self.discover_by_time_period(start_date, end_date, limit=needed)
                    all_markets.extend(markets)
                    self.stats["discovered"] += len(markets)
                except Exception as e:
                    logger.error("time_period_parse_error", period=period, error=str(e))
        
        # Fill remaining gap with general discovery
        remaining_needed = max(0, gaps["needed_total"] - len(all_markets))
        if remaining_needed > 0:
            logger.info("filling_remaining_gap", needed=remaining_needed)
            # Discover resolved markets
            markets = []
            offset = 0
            batch_size = 100
            
            while len(markets) < remaining_needed:
                try:
                    batch = self.gamma_client.get_markets(
                        status="resolved",
                        limit=batch_size,
                        offset=offset,
                    )
                    
                    if not batch:
                        break
                    
                    for market_data in batch:
                        if not isinstance(market_data, dict):
                            continue
                        
                        market_id = market_data.get("id") or market_data.get("event_id")
                        if not market_id:
                            continue
                        
                        import json
                        clob_token_ids_raw = market_data.get("clobTokenIds") or market_data.get("clob_token_ids", [])
                        if isinstance(clob_token_ids_raw, str):
                            try:
                                token_ids = json.loads(clob_token_ids_raw)
                            except:
                                token_ids = []
                        else:
                            token_ids = clob_token_ids_raw if isinstance(clob_token_ids_raw, list) else []
                        
                        markets.append({
                            "source": "gamma",
                            "market_id": market_id,
                            "condition_id": market_id,
                            "token_ids": token_ids,
                            "market_data": market_data,
                        })
                    
                    offset += len(batch)
                    if len(batch) < batch_size:
                        break
                    
                    time.sleep(0.1)
                    
                except Exception as e:
                    logger.error("general_discovery_error", error=str(e))
                    break
            
            all_markets.extend(markets)
            self.stats["discovered"] += len(markets)
        
        # Deduplicate
        seen_ids = set()
        unique_markets = []
        for market in all_markets:
            market_id = market["market_id"]
            if market_id not in seen_ids:
                seen_ids.add(market_id)
                unique_markets.append(market)
        
        logger.info("deduplication_complete", unique=len(unique_markets), total=len(all_markets))
        
        # Sync to database
        synced = self.sync_markets(unique_markets)
        
        return {
            **self.stats,
            "final_count": len(unique_markets),
            "synced": synced,
        }


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Discover markets with temporal and categorical diversity"
    )
    parser.add_argument(
        "--target-count",
        type=int,
        default=50000,
        help="Target total market count (default: 50000)",
    )
    parser.add_argument(
        "--ensure-diversity",
        action="store_true",
        help="Ensure temporal and categorical diversity",
    )
    parser.add_argument(
        "--max-runtime-hours",
        type=float,
        default=12.0,
        help="Maximum runtime in hours (default: 12.0, 0 = no limit)",
    )
    
    args = parser.parse_args()
    
    discovery = DiverseMarketDiscovery()
    
    try:
        max_runtime = args.max_runtime_hours if args.max_runtime_hours > 0 else None
        results = discovery.discover_diverse_markets(
            target_count=args.target_count,
            ensure_diversity=args.ensure_diversity,
            max_runtime_hours=max_runtime,
        )
        
        print("\n" + "=" * 60)
        print("DIVERSE MARKET DISCOVERY RESULTS")
        print("=" * 60)
        print(f"Discovered: {results['discovered']:,} markets")
        print(f"Synced: {results['synced']:,} markets")
        print(f"Skipped: {results['skipped']:,} markets")
        print()
        print("Distribution by Category:")
        for category, count in sorted(results['by_category'].items(), key=lambda x: x[1], reverse=True)[:10]:
            print(f"  {category}: {count:,}")
        print()
        print("Distribution by Time Period:")
        for period, count in sorted(results['by_time_period'].items(), reverse=True)[:10]:
            print(f"  {period}: {count:,}")
        print("=" * 60 + "\n")
        
    finally:
        discovery.gamma_client.close()
        discovery.clob_client.close()
        discovery.data_client.close()


if __name__ == "__main__":
    main()
