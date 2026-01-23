#!/usr/bin/env python3
"""
Validate OHLCV Construction from Trades

Compares OHLCV bars built from trades vs /prices-history API to ensure accuracy.
Tests multiple timeframes and validates aggregation logic.

Usage:
    # Validate on 10 markets with both data sources
    python scripts/validate_ohlcv_construction.py --sample-size 10
    
    # Validate specific market
    python scripts/validate_ohlcv_construction.py --market-id <id>
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Optional

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.core.models import OHLCVBar
from polytrader.core.types import Timeframe
from polytrader.data.ingestion.ohlcv_builder import OHLCVBuilder
from polytrader.data.polymarket import CLOBClient, DataClient
from polytrader.data.storage import get_database, MarketRepository, OutcomeRepository
from sqlalchemy import text

setup_logging()
logger = get_logger(__name__)


class OHLCVValidation:
    """Validate OHLCV construction from trades."""
    
    def __init__(self):
        self.database = get_database()
        self.clob_client = CLOBClient()
        self.data_client = DataClient()
        self.ohlcv_builder = OHLCVBuilder()
        
        self.validation_results = []
    
    def get_test_markets(
        self,
        market_id: Optional[str] = None,
        sample_size: int = 10,
    ) -> List[Dict]:
        """Get markets for validation.
        
        Args:
            market_id: Specific market ID to test.
            sample_size: Number of markets to sample.
            
        Returns:
            List of market dictionaries with identifiers.
        """
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            if market_id:
                market = market_repo.get(market_id)
                if not market:
                    return []
                
                outcomes = outcome_repo.get_by_market(market_id)
                token_ids = [
                    o.clob_token_id for o in outcomes
                    if o.clob_token_id
                ]
                return [{
                    "market_id": market_id,
                    "token_ids": token_ids,
                }]
            
            # Get markets with both prices-history and trades data
            query = text("""
                SELECT DISTINCT m.id
                FROM markets m
                INNER JOIN outcomes o ON m.id = o.market_id
                INNER JOIN ohlcv_bars b ON m.id = b.market_id AND o.id = b.outcome_id
                WHERE m.status = 'open'
                AND o.clob_token_id IS NOT NULL
                GROUP BY m.id
                HAVING COUNT(b.id) > 10
                ORDER BY COUNT(b.id) DESC
                LIMIT :limit
            """)
            
            results = session.execute(query, {"limit": sample_size}).fetchall()
            market_ids = [row[0] for row in results]
            
            markets = []
            for market_id in market_ids:
                outcomes = outcome_repo.get_by_market(market_id)
                token_ids = [
                    o.clob_token_id for o in outcomes
                    if o.clob_token_id
                ]
                if token_ids:
                    markets.append({
                        "market_id": market_id,
                        "token_ids": token_ids,
                    })
            
            return markets
    
    def fetch_prices_history(
        self,
        token_id: str,
        start_date: datetime,
        end_date: datetime,
    ) -> List[Dict]:
        """Fetch price history from /prices-history API.
        
        Args:
            token_id: CLOB token ID.
            start_date: Start date.
            end_date: End date.
            
        Returns:
            List of price history entries.
        """
        try:
            history = self.clob_client.get_price_history(
                token_id=token_id,
                market_id=token_id,  # Use token_id for market parameter
                start_ts=int(start_date.timestamp()),
                end_ts=int(end_date.timestamp()),
                interval="1h",
            )
            
            return history if history else []
        except Exception as e:
            logger.error("prices_history_fetch_failed", token_id=token_id, error=str(e))
            return []
    
    def fetch_trades_for_market(
        self,
        market_id: str,
        token_id: str,
        start_date: datetime,
        end_date: datetime,
        max_trades: int = 10000,
    ) -> List[Dict]:
        """Fetch trades for a market.
        
        Args:
            market_id: Market ID.
            token_id: CLOB token ID.
            start_date: Start date.
            end_date: End date.
            max_trades: Maximum trades to fetch.
            
        Returns:
            List of trade dictionaries.
        """
        trades = []
        offset = 0
        
        while len(trades) < max_trades:
            try:
                batch = self.data_client.get_trades(
                    market_id=market_id,
                    limit=1000,
                    offset=offset,
                )
                
                if not batch:
                    break
                
                # Filter for this token and date range
                for trade in batch:
                    trade_asset = trade.get("asset") or trade.get("token_id")
                    if trade_asset != token_id:
                        continue
                    
                    ts = trade.get("timestamp")
                    if isinstance(ts, (int, float)):
                        if ts > 4102444800:  # Milliseconds
                            ts = ts // 1000
                        trade_dt = datetime.fromtimestamp(ts)
                        if start_date <= trade_dt <= end_date:
                            trades.append({
                                "timestamp": ts,
                                "price": float(trade.get("price", 0)),
                                "size": float(trade.get("size", 0)),
                            })
                
                if len(batch) < 1000:
                    break
                
                offset += len(batch)
                
            except Exception as e:
                logger.error("trades_fetch_failed", market_id=market_id, error=str(e))
                break
        
        return trades
    
    def build_ohlcv_from_prices_history(
        self,
        history: List[Dict],
        market_id: str,
        outcome_id: str,
        timeframe: Timeframe,
    ) -> List[OHLCVBar]:
        """Build OHLCV bars from prices-history data.
        
        Args:
            history: Price history entries.
            market_id: Market ID.
            outcome_id: Outcome ID.
            timeframe: Timeframe.
            
        Returns:
            List of OHLCV bars.
        """
        if not history:
            return []
        
        # Group by timeframe bucket
        timeframe_seconds = self.ohlcv_builder._get_timeframe_seconds(timeframe)
        bars_dict = {}
        
        for entry in history:
            ts = entry.get("t") or entry.get("timestamp")
            price = entry.get("p") or entry.get("price")
            
            if not ts or not price:
                continue
            
            # Convert to seconds if milliseconds
            if ts > 4102444800:
                ts = ts // 1000
            
            # Calculate bucket
            bucket_ts = (ts // timeframe_seconds) * timeframe_seconds
            
            if bucket_ts not in bars_dict:
                bars_dict[bucket_ts] = {
                    "prices": [],
                    "timestamps": [],
                }
            
            bars_dict[bucket_ts]["prices"].append(Decimal(str(price)))
            bars_dict[bucket_ts]["timestamps"].append(ts)
        
        # Build bars
        bars = []
        for bucket_ts in sorted(bars_dict.keys()):
            bucket = bars_dict[bucket_ts]
            prices = bucket["prices"]
            
            if not prices:
                continue
            
            bar = OHLCVBar(
                market_id=market_id,
                outcome_id=outcome_id,
                timestamp=datetime.fromtimestamp(bucket_ts),
                timeframe=timeframe,
                open=prices[0],
                high=max(prices),
                low=min(prices),
                close=prices[-1],
                volume=Decimal("0"),  # Prices-history doesn't have volume
            )
            bars.append(bar)
        
        return bars
    
    def validate_market(
        self,
        market: Dict,
        days: int = 7,
    ) -> Dict:
        """Validate OHLCV construction for a market.
        
        Args:
            market: Market dictionary.
            days: Number of days to validate.
            
        Returns:
            Validation result dictionary.
        """
        market_id = market["market_id"]
        token_id = market["token_ids"][0] if market["token_ids"] else None
        
        if not token_id:
            return {
                "market_id": market_id,
                "success": False,
                "error": "no_token_id",
            }
        
        # Calculate date range
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days)
        
        # Fetch prices-history
        prices_history = self.fetch_prices_history(token_id, start_date, end_date)
        
        # Fetch trades
        trades = self.fetch_trades_for_market(market_id, token_id, start_date, end_date)
        
        if not prices_history and not trades:
            return {
                "market_id": market_id,
                "success": False,
                "error": "no_data_available",
            }
        
        # Build OHLCV from both sources
        bars_from_prices = []
        bars_from_trades = []
        
        if prices_history:
            bars_from_prices = self.build_ohlcv_from_prices_history(
                history=prices_history,
                market_id=market_id,
                outcome_id=token_id,
                timeframe=Timeframe.HOUR_1,
            )
        
        if trades:
            bars_from_trades = self.ohlcv_builder.build_from_trades(
                trades=trades,
                market_id=market_id,
                outcome_id=token_id,
                timeframe=Timeframe.HOUR_1,
                start_date=start_date,
                end_date=end_date,
            )
        
        # Compare results
        comparison = self.compare_bars(
            bars_from_prices=bars_from_prices,
            bars_from_trades=bars_from_trades,
        )
        
        return {
            "market_id": market_id,
            "token_id": token_id,
            "success": True,
            "prices_history_bars": len(bars_from_prices),
            "trades_bars": len(bars_from_trades),
            "comparison": comparison,
        }
    
    def compare_bars(
        self,
        bars_from_prices: List[OHLCVBar],
        bars_from_trades: List[OHLCVBar],
    ) -> Dict:
        """Compare OHLCV bars from two sources.
        
        Args:
            bars_from_prices: Bars from /prices-history.
            bars_from_trades: Bars from trades.
            
        Returns:
            Comparison dictionary.
        """
        if not bars_from_prices or not bars_from_trades:
            return {
                "can_compare": False,
                "reason": "missing_data",
            }
        
        # Create timestamp index for prices bars
        prices_by_ts = {
            int(bar.timestamp.timestamp()): bar
            for bar in bars_from_prices
        }
        
        # Compare matching timestamps
        matches = 0
        price_diffs = []
        close_diffs = []
        
        for trade_bar in bars_from_trades:
            ts = int(trade_bar.timestamp.timestamp())
            if ts in prices_by_ts:
                price_bar = prices_by_ts[ts]
                matches += 1
                
                # Compare close prices (most important)
                close_diff = abs(float(trade_bar.close - price_bar.close))
                close_diffs.append(close_diff)
                
                # Compare high/low
                high_diff = abs(float(trade_bar.high - price_bar.high))
                low_diff = abs(float(trade_bar.low - price_bar.low))
                price_diffs.append(max(high_diff, low_diff, close_diff))
        
        avg_close_diff = sum(close_diffs) / len(close_diffs) if close_diffs else 0.0
        max_close_diff = max(close_diffs) if close_diffs else 0.0
        
        return {
            "can_compare": True,
            "matching_timestamps": matches,
            "total_prices_bars": len(bars_from_prices),
            "total_trades_bars": len(bars_from_trades),
            "match_rate": matches / len(bars_from_trades) * 100 if bars_from_trades else 0.0,
            "avg_close_price_diff": avg_close_diff,
            "max_close_price_diff": max_close_diff,
            "price_diffs": price_diffs[:10],  # Sample
        }
    
    def run_validation(
        self,
        market_id: Optional[str] = None,
        sample_size: int = 10,
        days: int = 7,
    ) -> Dict:
        """Run validation tests.
        
        Args:
            market_id: Specific market ID to test.
            sample_size: Number of markets to test.
            days: Number of days to validate.
            
        Returns:
            Validation results dictionary.
        """
        logger.info(
            "starting_ohlcv_validation",
            market_id=market_id,
            sample_size=sample_size,
            days=days,
        )
        
        markets = self.get_test_markets(
            market_id=market_id,
            sample_size=sample_size,
        )
        
        if not markets:
            logger.warning("no_markets_for_validation")
            return {"results": [], "summary": {}}
        
        # Validate each market
        for market in markets:
            result = self.validate_market(market, days=days)
            self.validation_results.append(result)
        
        # Calculate summary statistics
        successful = [r for r in self.validation_results if r.get("success")]
        comparable = [
            r for r in successful
            if r.get("comparison", {}).get("can_compare", False)
        ]
        
        summary = {
            "total_tested": len(self.validation_results),
            "successful": len(successful),
            "comparable": len(comparable),
            "avg_match_rate": (
                sum(r["comparison"]["match_rate"] for r in comparable) / len(comparable)
                if comparable else 0.0
            ),
            "avg_price_diff": (
                sum(r["comparison"]["avg_close_price_diff"] for r in comparable) / len(comparable)
                if comparable else 0.0
            ),
            "max_price_diff": (
                max(r["comparison"]["max_close_price_diff"] for r in comparable)
                if comparable else 0.0
            ),
        }
        
        logger.info("validation_complete", **summary)
        
        return {
            "results": self.validation_results,
            "summary": summary,
        }


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Validate OHLCV construction from trades vs prices-history"
    )
    parser.add_argument(
        "--market-id",
        type=str,
        help="Specific market ID to validate",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=10,
        help="Number of markets to test (default: 10)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of days to validate (default: 7)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="logs/ohlcv_validation_results.json",
        help="Output file for results JSON",
    )
    
    args = parser.parse_args()
    
    validator = OHLCVValidation()
    
    try:
        results = validator.run_validation(
            market_id=args.market_id,
            sample_size=args.sample_size,
            days=args.days,
        )
        
        # Save results
        import json
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(results, indent=2, default=str))
        
        # Print summary
        print("\n" + "=" * 60)
        print("OHLCV CONSTRUCTION VALIDATION RESULTS")
        print("=" * 60)
        summary = results["summary"]
        print(f"Total Tested: {summary['total_tested']}")
        print(f"Successful: {summary['successful']}")
        print(f"Comparable: {summary['comparable']}")
        print()
        if summary['comparable'] > 0:
            print(f"Average Match Rate: {summary['avg_match_rate']:.1f}%")
            print(f"Average Price Difference: {summary['avg_price_diff']:.6f}")
            print(f"Max Price Difference: {summary['max_price_diff']:.6f}")
        print()
        print(f"Results saved to: {output_path}")
        print("=" * 60 + "\n")
        
    finally:
        validator.clob_client.close()
        validator.data_client.close()


if __name__ == "__main__":
    main()
