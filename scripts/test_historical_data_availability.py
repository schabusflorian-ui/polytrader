#!/usr/bin/env python3
"""
Test Historical Data Availability

Tests which markets have data available from which sources to identify patterns
and prioritize data collection.

Usage:
    # Test 1,000 markets across different categories
    python scripts/test_historical_data_availability.py --sample-size 1000
    
    # Test specific market types
    python scripts/test_historical_data_availability.py --resolved-only --sample-size 500
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.polymarket import CLOBClient, DataClient
from polytrader.data.storage import get_database
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class HistoricalDataAvailabilityTester:
    """Test data availability across different sources."""
    
    def __init__(self):
        self.database = get_database()
        self.clob_client = CLOBClient()
        self.data_client = DataClient()
        
        self.results = {
            "total_tested": 0,
            "prices_history_success": 0,
            "prices_history_failed": 0,
            "trades_api_success": 0,
            "trades_api_failed": 0,
            "clob_trades_success": 0,
            "clob_trades_failed": 0,
            "by_status": {},
            "by_category": {},
            "by_volume_tier": {},
            "by_age": {},
            "detailed_results": [],
        }
    
    def get_test_markets(
        self,
        sample_size: int = 1000,
        resolved_only: bool = False,
        active_only: bool = False,
    ) -> List[Dict]:
        """Get sample markets for testing.
        
        Args:
            sample_size: Number of markets to test.
            resolved_only: Only test resolved markets.
            active_only: Only test active markets.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        with self.database.session() as session:
            query = text("""
                SELECT 
                    m.id as market_id,
                    m.status,
                    m.category,
                    m.volume_total,
                    m.created_at,
                    m.resolution_date,
                    o.id as outcome_id,
                    o.clob_token_id
                FROM markets m
                INNER JOIN outcomes o ON m.id = o.market_id
                WHERE 1=1
            """)
            
            if resolved_only:
                query = text(str(query).replace("WHERE 1=1", "WHERE m.status = 'resolved'"))
            elif active_only:
                query = text(str(query).replace("WHERE 1=1", "WHERE m.status = 'open'"))
            
            query = text(f"{str(query)} ORDER BY RANDOM() LIMIT :limit")
            
            results = session.execute(query, {"limit": sample_size}).fetchall()
            
            markets = []
            for row in results:
                market_id, status, category, volume, created_at, resolution_date, outcome_id, token_id = row
                markets.append({
                    "market_id": market_id,
                    "status": status,
                    "category": category or "unknown",
                    "volume_total": float(volume) if volume else 0.0,
                    "created_at": created_at.isoformat() if created_at else None,
                    "resolution_date": resolution_date.isoformat() if resolution_date else None,
                    "outcome_id": outcome_id,
                    "token_id": token_id,
                })
            
            logger.info("test_markets_selected", count=len(markets))
            return markets
    
    def test_prices_history(self, market: Dict) -> Dict:
        """Test /prices-history endpoint.
        
        Args:
            market: Market dictionary with identifiers.
            
        Returns:
            Test result dictionary.
        """
        token_id = market.get("token_id")
        if not token_id:
            return {
                "source": "prices_history",
                "success": False,
                "error": "no_token_id",
                "data_points": 0,
            }
        
        try:
            # Try with max interval first
            history = self.clob_client.get_price_history(
                token_id=token_id,
                market_id=market["market_id"],
                interval="max",
            )
            
            data_points = len(history) if history else 0
            
            return {
                "source": "prices_history",
                "success": data_points > 0,
                "data_points": data_points,
                "error": None if data_points > 0 else "empty_response",
            }
        except Exception as e:
            return {
                "source": "prices_history",
                "success": False,
                "error": str(e)[:100],
                "data_points": 0,
            }
    
    def test_trades_api(self, market: Dict, max_trades: int = 100) -> Dict:
        """Test Data API /trades endpoint.
        
        Args:
            market: Market dictionary with identifiers.
            max_trades: Maximum trades to fetch for testing.
            
        Returns:
            Test result dictionary.
        """
        market_id = market.get("market_id")
        token_id = market.get("token_id")
        
        try:
            # Fetch trades with market filter
            trades = self.data_client.get_trades(
                market_id=market_id,
                limit=max_trades,
                offset=0,
            )
            
            # Filter for this specific token if we have token_id
            if token_id:
                relevant_trades = [
                    t for t in trades
                    if t.get("asset") == token_id or t.get("token_id") == token_id
                ]
            else:
                relevant_trades = [
                    t for t in trades
                    if t.get("conditionId") == market_id
                ]
            
            return {
                "source": "trades_api",
                "success": len(relevant_trades) > 0,
                "trades_found": len(relevant_trades),
                "error": None if relevant_trades else "no_trades",
            }
        except Exception as e:
            return {
                "source": "trades_api",
                "success": False,
                "error": str(e)[:100],
                "trades_found": 0,
            }
    
    def test_clob_trades(self, market: Dict) -> Dict:
        """Test CLOB /trades endpoint.
        
        Args:
            market: Market dictionary with identifiers.
            
        Returns:
            Test result dictionary.
        """
        market_id = market.get("market_id")
        token_id = market.get("token_id")
        
        try:
            # Try CLOB trades endpoint (may require auth)
            trades = self.clob_client.get_market_trades(
                condition_id=market_id,
                token_id=token_id,
                limit=100,
                offset=0,
                status="CONFIRMED",
            )
            
            return {
                "source": "clob_trades",
                "success": len(trades) > 0,
                "trades_found": len(trades),
                "error": None if trades else "no_trades",
            }
        except Exception as e:
            error_str = str(e)
            # Check if it's an auth error (expected for some cases)
            if "authentication" in error_str.lower() or "401" in error_str:
                return {
                    "source": "clob_trades",
                    "success": False,
                    "error": "auth_required",
                    "trades_found": 0,
                }
            return {
                "source": "clob_trades",
                "success": False,
                "error": error_str[:100],
                "trades_found": 0,
            }
    
    def categorize_market(self, market: Dict) -> Dict[str, str]:
        """Categorize market for analysis.
        
        Args:
            market: Market dictionary.
            
        Returns:
            Dictionary with categorization fields.
        """
        volume = market.get("volume_total", 0.0)
        status = market.get("status", "unknown")
        category = market.get("category", "unknown")
        
        # Volume tier
        if volume >= 10000:
            volume_tier = "high"
        elif volume >= 1000:
            volume_tier = "medium"
        else:
            volume_tier = "low"
        
        # Age (days since creation or resolution)
        created_at = market.get("created_at")
        resolution_date = market.get("resolution_date")
        
        age_days = None
        if resolution_date:
            try:
                resolved_dt = datetime.fromisoformat(resolution_date.replace("Z", "+00:00"))
                age_days = (datetime.utcnow() - resolved_dt.replace(tzinfo=None)).days
            except:
                pass
        elif created_at:
            try:
                created_dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
                age_days = (datetime.utcnow() - created_dt.replace(tzinfo=None)).days
            except:
                pass
        
        age_category = None
        if age_days is not None:
            if age_days <= 30:
                age_category = "recent"
            elif age_days <= 90:
                age_category = "medium_age"
            else:
                age_category = "old"
        
        return {
            "status": status,
            "category": category,
            "volume_tier": volume_tier,
            "age_category": age_category or "unknown",
            "age_days": age_days,
        }
    
    def test_market(self, market: Dict, rate_limit_delay: float = 0.1) -> Dict:
        """Test all data sources for a market.
        
        Args:
            market: Market dictionary.
            rate_limit_delay: Delay between API calls.
            
        Returns:
            Complete test result dictionary.
        """
        categorization = self.categorize_market(market)
        
        # Test each source
        prices_history_result = self.test_prices_history(market)
        time.sleep(rate_limit_delay)
        
        trades_api_result = self.test_trades_api(market)
        time.sleep(rate_limit_delay)
        
        clob_trades_result = self.test_clob_trades(market)
        time.sleep(rate_limit_delay)
        
        result = {
            "market_id": market["market_id"],
            "status": market["status"],
            "category": categorization["category"],
            "volume_tier": categorization["volume_tier"],
            "age_category": categorization["age_category"],
            "age_days": categorization["age_days"],
            "prices_history": prices_history_result,
            "trades_api": trades_api_result,
            "clob_trades": clob_trades_result,
            "any_source_works": (
                prices_history_result.get("success") or
                trades_api_result.get("success") or
                clob_trades_result.get("success")
            ),
        }
        
        return result
    
    def run_tests(
        self,
        sample_size: int = 1000,
        resolved_only: bool = False,
        active_only: bool = False,
        rate_limit_delay: float = 0.1,
    ) -> Dict:
        """Run comprehensive availability tests.
        
        Args:
            sample_size: Number of markets to test.
            resolved_only: Only test resolved markets.
            active_only: Only test active markets.
            rate_limit_delay: Delay between API calls.
            
        Returns:
            Complete test results dictionary.
        """
        logger.info(
            "starting_availability_tests",
            sample_size=sample_size,
            resolved_only=resolved_only,
            active_only=active_only,
        )
        
        # Get test markets
        markets = self.get_test_markets(
            sample_size=sample_size,
            resolved_only=resolved_only,
            active_only=active_only,
        )
        
        self.results["total_tested"] = len(markets)
        
        # Test each market
        for i, market in enumerate(markets, 1):
            if i % 100 == 0:
                logger.info(
                    "test_progress",
                    tested=i,
                    total=len(markets),
                    success_rate=self._calculate_success_rate(),
                )
            
            result = self.test_market(market, rate_limit_delay=rate_limit_delay)
            self.results["detailed_results"].append(result)
            
            # Update statistics
            self._update_statistics(result)
        
        # Calculate final statistics
        final_stats = self._calculate_final_statistics()
        
        logger.info(
            "availability_tests_completed",
            total_tested=self.results["total_tested"],
            **final_stats,
        )
        
        return {
            "summary": final_stats,
            "detailed_results": self.results["detailed_results"],
            "by_status": self.results["by_status"],
            "by_category": self.results["by_category"],
            "by_volume_tier": self.results["by_volume_tier"],
            "by_age": self.results["by_age"],
        }
    
    def _update_statistics(self, result: Dict) -> None:
        """Update running statistics.
        
        Args:
            result: Test result dictionary.
        """
        # Update source-specific counts
        if result["prices_history"]["success"]:
            self.results["prices_history_success"] += 1
        else:
            self.results["prices_history_failed"] += 1
        
        if result["trades_api"]["success"]:
            self.results["trades_api_success"] += 1
        else:
            self.results["trades_api_failed"] += 1
        
        if result["clob_trades"]["success"]:
            self.results["clob_trades_success"] += 1
        else:
            self.results["clob_trades_failed"] += 1
        
        # Update by status
        status = result["status"]
        if status not in self.results["by_status"]:
            self.results["by_status"][status] = {
                "total": 0,
                "prices_history_success": 0,
                "trades_api_success": 0,
                "clob_trades_success": 0,
            }
        self.results["by_status"][status]["total"] += 1
        if result["prices_history"]["success"]:
            self.results["by_status"][status]["prices_history_success"] += 1
        if result["trades_api"]["success"]:
            self.results["by_status"][status]["trades_api_success"] += 1
        if result["clob_trades"]["success"]:
            self.results["by_status"][status]["clob_trades_success"] += 1
        
        # Update by category
        category = result["category"]
        if category not in self.results["by_category"]:
            self.results["by_category"][category] = {
                "total": 0,
                "prices_history_success": 0,
                "trades_api_success": 0,
                "clob_trades_success": 0,
            }
        self.results["by_category"][category]["total"] += 1
        if result["prices_history"]["success"]:
            self.results["by_category"][category]["prices_history_success"] += 1
        if result["trades_api"]["success"]:
            self.results["by_category"][category]["trades_api_success"] += 1
        if result["clob_trades"]["success"]:
            self.results["by_category"][category]["clob_trades_success"] += 1
        
        # Update by volume tier
        volume_tier = result["volume_tier"]
        if volume_tier not in self.results["by_volume_tier"]:
            self.results["by_volume_tier"][volume_tier] = {
                "total": 0,
                "prices_history_success": 0,
                "trades_api_success": 0,
                "clob_trades_success": 0,
            }
        self.results["by_volume_tier"][volume_tier]["total"] += 1
        if result["prices_history"]["success"]:
            self.results["by_volume_tier"][volume_tier]["prices_history_success"] += 1
        if result["trades_api"]["success"]:
            self.results["by_volume_tier"][volume_tier]["trades_api_success"] += 1
        if result["clob_trades"]["success"]:
            self.results["by_volume_tier"][volume_tier]["clob_trades_success"] += 1
        
        # Update by age
        age_category = result["age_category"]
        if age_category not in self.results["by_age"]:
            self.results["by_age"][age_category] = {
                "total": 0,
                "prices_history_success": 0,
                "trades_api_success": 0,
                "clob_trades_success": 0,
            }
        self.results["by_age"][age_category]["total"] += 1
        if result["prices_history"]["success"]:
            self.results["by_age"][age_category]["prices_history_success"] += 1
        if result["trades_api"]["success"]:
            self.results["by_age"][age_category]["trades_api_success"] += 1
        if result["clob_trades"]["success"]:
            self.results["by_age"][age_category]["clob_trades_success"] += 1
    
    def _calculate_success_rate(self) -> Dict:
        """Calculate current success rates.
        
        Returns:
            Dictionary with success rates.
        """
        total = self.results["total_tested"]
        if total == 0:
            return {}
        
        return {
            "prices_history_rate": (
                self.results["prices_history_success"] / total * 100
                if total > 0 else 0
            ),
            "trades_api_rate": (
                self.results["trades_api_success"] / total * 100
                if total > 0 else 0
            ),
            "clob_trades_rate": (
                self.results["clob_trades_success"] / total * 100
                if total > 0 else 0
            ),
        }
    
    def _calculate_final_statistics(self) -> Dict:
        """Calculate final statistics.
        
        Returns:
            Dictionary with final statistics.
        """
        total = self.results["total_tested"]
        
        return {
            "total_tested": total,
            "prices_history": {
                "success": self.results["prices_history_success"],
                "failed": self.results["prices_history_failed"],
                "success_rate": (
                    self.results["prices_history_success"] / total * 100
                    if total > 0 else 0
                ),
            },
            "trades_api": {
                "success": self.results["trades_api_success"],
                "failed": self.results["trades_api_failed"],
                "success_rate": (
                    self.results["trades_api_success"] / total * 100
                    if total > 0 else 0
                ),
            },
            "clob_trades": {
                "success": self.results["clob_trades_success"],
                "failed": self.results["clob_trades_failed"],
                "success_rate": (
                    self.results["clob_trades_success"] / total * 100
                    if total > 0 else 0
                ),
            },
            "any_source_works": sum(
                1 for r in self.results["detailed_results"]
                if r.get("any_source_works", False)
            ),
        }


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Test historical data availability across different sources"
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=1000,
        help="Number of markets to test (default: 1000)",
    )
    parser.add_argument(
        "--resolved-only",
        action="store_true",
        help="Only test resolved markets",
    )
    parser.add_argument(
        "--active-only",
        action="store_true",
        help="Only test active markets",
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=0.1,
        help="Delay between API calls in seconds (default: 0.1)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="logs/historical_data_availability_test.json",
        help="Output file for results JSON",
    )
    
    args = parser.parse_args()
    
    tester = HistoricalDataAvailabilityTester()
    
    try:
        results = tester.run_tests(
            sample_size=args.sample_size,
            resolved_only=args.resolved_only,
            active_only=args.active_only,
            rate_limit_delay=args.rate_limit_delay,
        )
        
        # Save results
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(results, indent=2, default=str))
        
        # Print summary
        print("\n" + "=" * 60)
        print("HISTORICAL DATA AVAILABILITY TEST RESULTS")
        print("=" * 60)
        print(f"Total Markets Tested: {results['summary']['total_tested']:,}")
        print()
        print("Success Rates by Source:")
        print(f"  /prices-history: {results['summary']['prices_history']['success_rate']:.1f}%")
        print(f"  Trades API: {results['summary']['trades_api']['success_rate']:.1f}%")
        print(f"  CLOB Trades: {results['summary']['clob_trades']['success_rate']:.1f}%")
        print()
        print(f"Markets with Any Source Working: {results['summary']['any_source_works']:,}")
        print()
        print(f"Results saved to: {output_path}")
        print("=" * 60 + "\n")
        
    finally:
        tester.clob_client.close()
        tester.data_client.close()


if __name__ == "__main__":
    main()
