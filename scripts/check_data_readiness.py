#!/usr/bin/env python3
"""
Data Readiness Checker for Value Hunter Strategies.

Validates that sufficient data exists for reliable strategy testing:
- Minimum bars per market
- Temporal coverage
- Data quality
- Market diversity

Usage:
    python3 scripts/check_data_readiness.py --min-bars 50 --min-markets 10
"""

import sys
import argparse
from pathlib import Path
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from sqlalchemy import func, desc, and_

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel, OutcomeModel

setup_logging()
logger = get_logger(__name__)


class DataReadinessChecker:
    """Check if data is ready for strategy deployment."""
    
    def __init__(self, min_bars: int = 50, min_markets: int = 10):
        """Initialize checker.
        
        Args:
            min_bars: Minimum bars per market for reliability
            min_markets: Minimum number of markets needed
        """
        self.min_bars = min_bars
        self.min_markets = min_markets
        self.db = get_database()
        self.results = {}
    
    def check_total_data(self) -> dict:
        """Check total data volume."""
        with self.db.session() as session:
            total_bars = session.query(func.count(OHLCVBarModel.id)).scalar()
            total_markets = session.query(func.count(MarketModel.id.distinct())).scalar()
            
            market_bar_counts = (
                session.query(
                    OHLCVBarModel.market_id,
                    func.count(OHLCVBarModel.id).label('bar_count')
                )
                .group_by(OHLCVBarModel.market_id)
                .all()
            )
            
            markets_with_bars = len(market_bar_counts)
            
            result = {
                "total_bars": total_bars,
                "total_markets": total_markets,
                "markets_with_bars": markets_with_bars,
                "avg_bars_per_market": total_bars / markets_with_bars if markets_with_bars > 0 else 0,
                "status": "✅" if total_bars >= 500 else "⚠️",
            }
            
            self.results["total_data"] = result
            return result
    
    def check_market_coverage(self) -> dict:
        """Check market coverage and quality."""
        with self.db.session() as session:
            market_bar_counts = (
                session.query(
                    OHLCVBarModel.market_id,
                    func.count(OHLCVBarModel.id).label('bar_count'),
                    func.min(OHLCVBarModel.timestamp).label('earliest'),
                    func.max(OHLCVBarModel.timestamp).label('latest'),
                )
                .group_by(OHLCVBarModel.market_id)
                .having(func.count(OHLCVBarModel.id) >= self.min_bars)
                .order_by(desc('bar_count'))
                .all()
            )
            
            ready_markets = len(market_bar_counts)
            
            # Calculate temporal coverage
            temporal_spans = []
            for _, _, earliest, latest in market_bar_counts:
                if earliest and latest:
                    span_hours = (latest - earliest).total_seconds() / 3600
                    temporal_spans.append(span_hours)
            
            avg_temporal_span = sum(temporal_spans) / len(temporal_spans) if temporal_spans else 0
            
            result = {
                "ready_markets": ready_markets,
                "min_bars_threshold": self.min_bars,
                "meets_minimum": ready_markets >= self.min_markets,
                "avg_temporal_span_hours": avg_temporal_span,
                "top_markets": [
                    {
                        "market_id": market_id[:16] + "...",
                        "bars": count,
                        "span_hours": (latest - earliest).total_seconds() / 3600,
                    }
                    for market_id, count, earliest, latest in market_bar_counts[:5]
                ],
                "status": "✅" if ready_markets >= self.min_markets else "⚠️",
            }
            
            self.results["market_coverage"] = result
            return result
    
    def check_data_freshness(self) -> dict:
        """Check how recent the data is."""
        with self.db.session() as session:
            latest_bar = (
                session.query(OHLCVBarModel)
                .order_by(desc(OHLCVBarModel.timestamp))
                .first()
            )
            
            if latest_bar:
                age_seconds = (datetime.now(timezone.utc) - latest_bar.timestamp.replace(tzinfo=timezone.utc)).total_seconds()
                age_minutes = age_seconds / 60
                is_fresh = age_minutes < 30  # Fresh if < 30 minutes old
                
                # Check collection rate
                recent_cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
                recent_bars = (
                    session.query(func.count(OHLCVBarModel.id))
                    .filter(OHLCVBarModel.created_at >= recent_cutoff)
                    .scalar()
                )
                
                result = {
                    "latest_bar_time": latest_bar.timestamp.isoformat(),
                    "age_minutes": age_minutes,
                    "is_fresh": is_fresh,
                    "bars_last_hour": recent_bars,
                    "collection_active": recent_bars > 0,
                    "status": "✅" if is_fresh and recent_bars > 0 else "⚠️",
                }
            else:
                result = {
                    "latest_bar_time": None,
                    "age_minutes": None,
                    "is_fresh": False,
                    "bars_last_hour": 0,
                    "collection_active": False,
                    "status": "❌",
                }
            
            self.results["data_freshness"] = result
            return result
    
    def check_market_diversity(self) -> dict:
        """Check diversity of markets."""
        with self.db.session() as session:
            # Get markets with OHLCV data
            markets_with_data = (
                session.query(MarketModel)
                .join(OHLCVBarModel, MarketModel.id == OHLCVBarModel.market_id)
                .distinct()
                .all()
            )
            
            # Analyze categories
            categories = {}
            volume_ranges = {"low": 0, "medium": 0, "high": 0}
            
            for market in markets_with_data:
                # Category diversity
                cat = market.category or "unknown"
                categories[cat] = categories.get(cat, 0) + 1
                
                # Volume diversity
                volume = float(market.volume_24h) if market.volume_24h else 0
                if volume < 1000:
                    volume_ranges["low"] += 1
                elif volume < 10000:
                    volume_ranges["medium"] += 1
                else:
                    volume_ranges["high"] += 1
            
            result = {
                "total_markets_with_data": len(markets_with_data),
                "unique_categories": len(categories),
                "category_distribution": categories,
                "volume_distribution": volume_ranges,
                "is_diverse": len(categories) >= 3,
                "status": "✅" if len(categories) >= 3 else "⚠️",
            }
            
            self.results["diversity"] = result
            return result
    
    def check_signal_potential(self) -> dict:
        """Estimate signal generation potential."""
        with self.db.session() as session:
            # Get markets with sufficient bars
            ready_markets = (
                session.query(
                    OHLCVBarModel.market_id,
                    func.count(OHLCVBarModel.id).label('bar_count')
                )
                .group_by(OHLCVBarModel.market_id)
                .having(func.count(OHLCVBarModel.id) >= self.min_bars)
                .all()
            )
            
            # Estimate based on readiness
            ready_count = len(ready_markets)
            
            # Very rough estimation: ~5-10% of markets might generate signals
            estimated_signal_rate = 0.075  # 7.5%
            expected_signals = int(ready_count * estimated_signal_rate)
            
            result = {
                "markets_ready_for_analysis": ready_count,
                "estimated_signal_rate": estimated_signal_rate,
                "expected_signals_per_scan": expected_signals,
                "potential": "high" if ready_count >= 20 else "medium" if ready_count >= 10 else "low",
                "status": "✅" if ready_count >= 10 else "⚠️",
            }
            
            self.results["signal_potential"] = result
            return result
    
    def generate_report(self) -> dict:
        """Generate comprehensive readiness report."""
        print("\n" + "=" * 70)
        print("DATA READINESS REPORT")
        print("=" * 70)
        print(f"\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Criteria: {self.min_bars}+ bars/market, {self.min_markets}+ markets")
        
        # Run all checks
        total_data = self.check_total_data()
        market_coverage = self.check_market_coverage()
        freshness = self.check_data_freshness()
        diversity = self.check_market_diversity()
        signal_potential = self.check_signal_potential()
        
        # Print results
        print("\n" + "-" * 70)
        print(f"{total_data['status']} TOTAL DATA VOLUME")
        print("-" * 70)
        print(f"Total OHLCV Bars: {total_data['total_bars']:,}")
        print(f"Total Markets: {total_data['total_markets']}")
        print(f"Markets with Bars: {total_data['markets_with_bars']}")
        print(f"Avg Bars/Market: {total_data['avg_bars_per_market']:.1f}")
        
        print("\n" + "-" * 70)
        print(f"{market_coverage['status']} MARKET COVERAGE")
        print("-" * 70)
        print(f"Markets Ready ({self.min_bars}+ bars): {market_coverage['ready_markets']}")
        print(f"Meets Minimum ({self.min_markets}+): {market_coverage['meets_minimum']}")
        print(f"Avg Temporal Span: {market_coverage['avg_temporal_span_hours']:.1f} hours")
        print("\nTop Markets by Bar Count:")
        for m in market_coverage['top_markets']:
            print(f"  - {m['market_id']}: {m['bars']} bars, {m['span_hours']:.1f}h span")
        
        print("\n" + "-" * 70)
        print(f"{freshness['status']} DATA FRESHNESS")
        print("-" * 70)
        if freshness['latest_bar_time']:
            print(f"Latest Bar: {freshness['latest_bar_time']}")
            print(f"Age: {freshness['age_minutes']:.1f} minutes")
            print(f"Collection Active: {'Yes' if freshness['collection_active'] else 'No'}")
            print(f"Bars Last Hour: {freshness['bars_last_hour']}")
        else:
            print("❌ No data found")
        
        print("\n" + "-" * 70)
        print(f"{diversity['status']} MARKET DIVERSITY")
        print("-" * 70)
        print(f"Markets with Data: {diversity['total_markets_with_data']}")
        print(f"Unique Categories: {diversity['unique_categories']}")
        print(f"Categories: {', '.join(diversity['category_distribution'].keys())}")
        print(f"Volume Distribution:")
        print(f"  Low (<$1k): {diversity['volume_distribution']['low']}")
        print(f"  Medium ($1k-$10k): {diversity['volume_distribution']['medium']}")
        print(f"  High (>$10k): {diversity['volume_distribution']['high']}")
        
        print("\n" + "-" * 70)
        print(f"{signal_potential['status']} SIGNAL GENERATION POTENTIAL")
        print("-" * 70)
        print(f"Markets Ready: {signal_potential['markets_ready_for_analysis']}")
        print(f"Estimated Signal Rate: {signal_potential['estimated_signal_rate']*100:.1f}%")
        print(f"Expected Signals/Scan: {signal_potential['expected_signals_per_scan']}")
        print(f"Potential: {signal_potential['potential'].upper()}")
        
        # Overall assessment
        print("\n" + "=" * 70)
        print("OVERALL ASSESSMENT")
        print("=" * 70)
        
        all_checks = [total_data, market_coverage, freshness, diversity, signal_potential]
        passed = sum(1 for check in all_checks if check["status"] == "✅")
        total = len(all_checks)
        
        if passed == total:
            status = "✅ READY FOR DEPLOYMENT"
            message = "All checks passed! Data is ready for signal monitoring and paper trading."
        elif passed >= 3:
            status = "⚠️  PARTIAL READINESS"
            message = "Some checks passed. Can proceed with caution. Monitor data quality."
        else:
            status = "❌ NOT READY"
            message = "Insufficient data. Continue collection before deployment."
        
        print(f"\n{status}")
        print(f"Checks Passed: {passed}/{total}")
        print(f"\n{message}")
        
        # Recommendations
        print("\n" + "-" * 70)
        print("RECOMMENDATIONS")
        print("-" * 70)
        
        if market_coverage['ready_markets'] < self.min_markets:
            print(f"⚠️  Need {self.min_markets - market_coverage['ready_markets']} more markets with {self.min_bars}+ bars")
            print(f"   Continue data collection for {24 - market_coverage['avg_temporal_span_hours']:.0f}+ more hours")
        
        if not freshness['collection_active']:
            print("⚠️  Data collection appears stopped. Restart continuous collection:")
            print("   python3 scripts/run_continuous_collection.py --trades 50000 --interval 5m --sleep 300 > continuous_collection.log 2>&1 &")
        
        if passed >= 3:
            print("✅ Can start signal monitoring:")
            print("   python3 scripts/monitor_signals_continuous.py --interval 300 --min-bars 30")
        
        if passed == total:
            print("✅ Can start paper trading:")
            print("   python3 scripts/paper_trading_simulator.py --capital 10000 --strategy value_hunter")
        
        print("\n" + "=" * 70 + "\n")
        
        return {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "criteria": {
                "min_bars": self.min_bars,
                "min_markets": self.min_markets,
            },
            "checks": {
                "total_data": total_data,
                "market_coverage": market_coverage,
                "freshness": freshness,
                "diversity": diversity,
                "signal_potential": signal_potential,
            },
            "summary": {
                "checks_passed": passed,
                "checks_total": total,
                "status": status,
                "ready": passed >= 3,
            },
        }


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Check data readiness for Value Hunter deployment"
    )
    parser.add_argument(
        "--min-bars",
        type=int,
        default=50,
        help="Minimum bars per market (default: 50)",
    )
    parser.add_argument(
        "--min-markets",
        type=int,
        default=10,
        help="Minimum number of markets (default: 10)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON",
    )
    
    args = parser.parse_args()
    
    checker = DataReadinessChecker(
        min_bars=args.min_bars,
        min_markets=args.min_markets,
    )
    
    report = checker.generate_report()
    
    if args.json:
        import json
        print(json.dumps(report, indent=2))
    
    # Exit code based on readiness
    sys.exit(0 if report["summary"]["ready"] else 1)


if __name__ == "__main__":
    main()
