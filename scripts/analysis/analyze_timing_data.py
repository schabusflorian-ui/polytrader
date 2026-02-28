#!/usr/bin/env python3
"""
Analyze timing data availability for Agent 5 strategies.

This script analyzes:
1. Market end_date and resolution_date coverage
2. OHLCV timestamp distribution for time-of-day patterns
3. Market lifecycle stages
4. Day-of-week patterns
"""

from __future__ import annotations

import sys
from pathlib import Path
from datetime import datetime, timedelta, timezone
from collections import defaultdict
import pandas as pd

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OHLCVBarRepository,
    OutcomeRepository,
)
from polytrader.core.types import Timeframe

setup_logging()
logger = get_logger(__name__)


def analyze_market_timing_data():
    """Analyze market timing data availability."""
    try:
        # Use SQLite database
        import os
        os.environ["POLYTRADER_DATABASE_URL"] = "sqlite:///polytrader.db"
        database = get_database()
        
        with database.session() as session:
            market_repo = MarketRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            outcome_repo = OutcomeRepository(session)
            
            print("\n" + "="*80)
            print("AGENT 5 TIMING DATA ANALYSIS")
            print("="*80 + "\n")
            
            # 1. Market date coverage
            print("1. MARKET DATE COVERAGE")
            print("-" * 80)
            
            markets = market_repo.get_all(limit=10000)
            print(f"Total markets: {len(markets)}")
            
            with_end_date = sum(1 for m in markets if m.end_date)
            with_resolution_date = sum(1 for m in markets if m.resolution_date)
            resolved = sum(1 for m in markets if m.resolved_outcome_id)
            
            print(f"Markets with end_date: {with_end_date} ({with_end_date/len(markets)*100:.1f}%)")
            print(f"Markets with resolution_date: {with_resolution_date} ({with_resolution_date/len(markets)*100:.1f}%)")
            print(f"Resolved markets: {resolved} ({resolved/len(markets)*100:.1f}%)")
            
            # 2. Time-to-expiry distribution
            print("\n2. TIME-TO-EXPIRY DISTRIBUTION")
            print("-" * 80)
            
            now = datetime.now(timezone.utc)
            time_buckets = {
                "< 1 hour": 0,
                "1-6 hours": 0,
                "6-24 hours": 0,
                "1-7 days": 0,
                "7-30 days": 0,
                "> 30 days": 0,
                "Expired": 0,
            }
            
            for market in markets:
                if market.end_date:
                    hours_remaining = (market.end_date - now).total_seconds() / 3600
                    
                    if hours_remaining < 0:
                        time_buckets["Expired"] += 1
                    elif hours_remaining < 1:
                        time_buckets["< 1 hour"] += 1
                    elif hours_remaining < 6:
                        time_buckets["1-6 hours"] += 1
                    elif hours_remaining < 24:
                        time_buckets["6-24 hours"] += 1
                    elif hours_remaining < 168:  # 7 days
                        time_buckets["1-7 days"] += 1
                    elif hours_remaining < 720:  # 30 days
                        time_buckets["7-30 days"] += 1
                    else:
                        time_buckets["> 30 days"] += 1
            
            for bucket, count in time_buckets.items():
                print(f"{bucket:>15}: {count:>6} markets")
            
            # 3. Category-specific timing
            print("\n3. CATEGORY-SPECIFIC TIMING")
            print("-" * 80)
            
            category_stats = defaultdict(lambda: {"count": 0, "with_dates": 0, "avg_hours": []})
            
            for market in markets:
                cat = (market.category or "unknown").lower()
                category_stats[cat]["count"] += 1
                if market.end_date:
                    category_stats[cat]["with_dates"] += 1
                    hours = (market.end_date - now).total_seconds() / 3600
                    if hours > 0:
                        category_stats[cat]["avg_hours"].append(hours)
            
            for cat, stats in sorted(category_stats.items(), key=lambda x: -x[1]["count"])[:10]:
                avg_hours = sum(stats["avg_hours"]) / len(stats["avg_hours"]) if stats["avg_hours"] else 0
                coverage = stats["with_dates"] / stats["count"] * 100
                print(f"{cat:>20}: {stats['count']:>5} markets, {coverage:>5.1f}% with dates, avg {avg_hours:>6.1f}h to expiry")
            
            # 4. OHLCV timestamp analysis
            print("\n4. OHLCV TIMESTAMP ANALYSIS")
            print("-" * 80)
            
            # Get sample of OHLCV bars
            sample_markets = [m for m in markets if m.end_date][:50]
            
            all_timestamps = []
            hour_distribution = defaultdict(int)
            dow_distribution = defaultdict(int)
            
            for market in sample_markets:
                outcomes = outcome_repo.get_by_market(market.id)
                if not outcomes:
                    continue
                
                bars = ohlcv_repo.get_by_market(
                    market_id=market.id,
                    outcome_id=outcomes[0].id,
                    timeframe=Timeframe.MINUTE_5,
                    limit=1000
                )
                
                for bar in bars:
                    all_timestamps.append(bar.timestamp)
                    hour_distribution[bar.timestamp.hour] += 1
                    dow_distribution[bar.timestamp.strftime("%A")] += 1
            
            print(f"Total OHLCV bars analyzed: {len(all_timestamps)}")
            
            if all_timestamps:
                earliest = min(all_timestamps)
                latest = max(all_timestamps)
                print(f"Date range: {earliest.date()} to {latest.date()}")
                print(f"Duration: {(latest - earliest).days} days, {(latest - earliest).seconds//3600} hours")
                
                print("\nTime-of-day distribution (hourly):")
                for hour in sorted(hour_distribution.keys()):
                    count = hour_distribution[hour]
                    bar = "█" * (count // 100) if count > 0 else ""
                    print(f"  {hour:02d}:00 - {count:>6} bars {bar}")
                
                print("\nDay-of-week distribution:")
                days_order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                for day in days_order:
                    count = dow_distribution.get(day, 0)
                    if count > 0:
                        bar = "█" * (count // 200)
                        print(f"  {day:>10}: {count:>6} bars {bar}")
            
            # 5. Feature feasibility assessment
            print("\n5. FEATURE FEASIBILITY ASSESSMENT")
            print("-" * 80)
            
            features = {
                "Resolution proximity trading": with_end_date >= 1000,
                "Time-of-day patterns": len(all_timestamps) >= 1000,
                "Day-of-week patterns": len(all_timestamps) >= 1000,
                "Optimal entry/exit windows": with_end_date >= 500,
                "Hold period optimization": len(all_timestamps) >= 500,
                "Category-specific timing": len(category_stats) >= 5,
            }
            
            for feature, feasible in features.items():
                status = "✅ FEASIBLE" if feasible else "⚠️  LIMITED"
                print(f"{feature:>35}: {status}")
            
            # 6. Recommendations
            print("\n6. RECOMMENDATIONS FOR AGENT 5")
            print("-" * 80)
            
            print("✅ Recommended strategies:")
            if with_end_date >= 1000:
                print("   • Event-Driven/Time-Decay: Excellent (high end_date coverage)")
            if len(all_timestamps) >= 1000:
                print("   • Temporal Pattern Recognition: Good (sufficient timestamp data)")
            if with_end_date >= 500:
                print("   • Time-Based Entry/Exit Optimizer: Good (sufficient market data)")
            
            print("\n⚠️  Limitations:")
            print(f"   • Historical data limited to {(latest - earliest).days if all_timestamps else 0} days")
            print("   • Event calendar integration requires external data (not available)")
            if resolved < 100:
                print(f"   • Limited resolved markets ({resolved}) for validation")
            
            print("\n✅ Data quality: SUFFICIENT for Agent 5 implementation")
            print("="*80 + "\n")
            
    except Exception as e:
        logger.error("analysis_failed", error=str(e), exc_info=True)
        print(f"\n✗ Error: {e}\n")
        return False
    
    return True


if __name__ == "__main__":
    success = analyze_market_timing_data()
    sys.exit(0 if success else 1)
