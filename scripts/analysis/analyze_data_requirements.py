#!/usr/bin/env python3
"""
Analyze data requirements for Value Hunter Agent.

This script checks what historical data exists and documents findings
for strategy development.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import os
# Use SQLite for development
os.environ["DATABASE_URL"] = "sqlite:///polytrader.db"

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OHLCVBarModel, OutcomeModel
from sqlalchemy import func

setup_logging()
logger = get_logger(__name__)


def analyze_data_requirements() -> dict:
    """Analyze data requirements for Value Hunter Agent.
    
    Returns:
        Dictionary with analysis results.
    """
    database = get_database()
    
    results = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "markets": {},
        "ohlcv": {},
        "resolutions": {},
        "recommendations": [],
    }
    
    with database.session() as session:
        # 1. Check total markets
        total_markets = session.query(func.count(MarketModel.id)).scalar()
        results["markets"]["total"] = total_markets
        
        if total_markets == 0:
            results["recommendations"].append("⚠️  NO MARKETS FOUND - Database needs to be populated")
            results["recommendations"].append("   Run: python scripts/discover_and_backfill_current.py")
            return results
        
        # 2. Check resolved markets (CRITICAL for value strategies)
        resolved_count = session.query(func.count(MarketModel.id)).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).scalar()
        results["resolutions"]["total_resolved"] = resolved_count
        results["resolutions"]["resolution_rate"] = (resolved_count / total_markets * 100) if total_markets > 0 else 0
        
        # 3. Check markets by category
        categories = session.query(
            MarketModel.category,
            func.count(MarketModel.id)
        ).group_by(MarketModel.category).all()
        
        results["markets"]["by_category"] = {cat: count for cat, count in categories if cat}
        
        # 4. Check resolved markets by category
        resolved_by_category = session.query(
            MarketModel.category,
            func.count(MarketModel.id)
        ).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).group_by(MarketModel.category).all()
        
        results["resolutions"]["by_category"] = {cat: count for cat, count in resolved_by_category if cat}
        
        # 5. Check OHLCV data
        total_bars = session.query(func.count(OHLCVBarModel.id)).scalar()
        results["ohlcv"]["total_bars"] = total_bars
        
        if total_bars > 0:
            # Get timeframe breakdown
            timeframe_counts = session.query(
                OHLCVBarModel.timeframe,
                func.count(OHLCVBarModel.id)
            ).group_by(OHLCVBarModel.timeframe).all()
            
            results["ohlcv"]["by_timeframe"] = {tf: count for tf, count in timeframe_counts}
            
            # Get date ranges
            earliest = session.query(func.min(OHLCVBarModel.timestamp)).scalar()
            latest = session.query(func.max(OHLCVBarModel.timestamp)).scalar()
            
            if earliest and latest:
                results["ohlcv"]["earliest"] = earliest.isoformat()
                results["ohlcv"]["latest"] = latest.isoformat()
                results["ohlcv"]["days_span"] = (latest - earliest).days
        
        # 6. Check markets with OHLCV data
        markets_with_data = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).scalar()
        results["markets"]["with_ohlcv_data"] = markets_with_data
        results["markets"]["without_ohlcv_data"] = total_markets - markets_with_data
        
        # 7. Generate recommendations
        if resolved_count < 100:
            results["recommendations"].append(
                f"⚠️  INSUFFICIENT RESOLUTION DATA: Only {resolved_count} resolved markets (need 100+)"
            )
            results["recommendations"].append(
                "   Value strategies need historical resolutions to calibrate probability estimates"
            )
        elif resolved_count < 500:
            results["recommendations"].append(
                f"⚠️  LIMITED RESOLUTION DATA: {resolved_count} resolved markets (ideal: 500+)"
            )
        else:
            results["recommendations"].append(
                f"✅ SUFFICIENT RESOLUTION DATA: {resolved_count} resolved markets"
            )
        
        if total_bars == 0:
            results["recommendations"].append("⚠️  NO OHLCV DATA - Cannot backtest strategies")
            results["recommendations"].append("   Run: python scripts/backfill_historical.py --all --days 180")
        elif results["ohlcv"].get("days_span", 0) < 90:
            results["recommendations"].append(
                f"⚠️  INSUFFICIENT OHLCV DATA: Only {results['ohlcv'].get('days_span', 0)} days (need 90+)"
            )
        elif results["ohlcv"].get("days_span", 0) < 180:
            results["recommendations"].append(
                f"⚠️  LIMITED OHLCV DATA: {results['ohlcv'].get('days_span', 0)} days (ideal: 180+)"
            )
        else:
            results["recommendations"].append(
                f"✅ SUFFICIENT OHLCV DATA: {results['ohlcv'].get('days_span', 0)} days"
            )
        
        if markets_with_data < 50:
            results["recommendations"].append(
                f"⚠️  LIMITED MARKET COVERAGE: Only {markets_with_data} markets with data (need 50+)"
            )
        else:
            results["recommendations"].append(
                f"✅ SUFFICIENT MARKET COVERAGE: {markets_with_data} markets with data"
            )
    
    return results


def print_analysis(results: dict) -> None:
    """Print analysis results.
    
    Args:
        results: Analysis results dictionary.
    """
    print("\n" + "=" * 70)
    print("VALUE HUNTER AGENT - DATA REQUIREMENTS ANALYSIS")
    print("=" * 70)
    print(f"\nAnalysis Date: {results['timestamp']}")
    
    # Markets
    print("\n" + "-" * 70)
    print("MARKET DATA")
    print("-" * 70)
    print(f"Total Markets: {results['markets'].get('total', 0)}")
    print(f"Markets with OHLCV Data: {results['markets'].get('with_ohlcv_data', 0)}")
    print(f"Markets without OHLCV Data: {results['markets'].get('without_ohlcv_data', 0)}")
    
    if results['markets'].get('by_category'):
        print("\nMarkets by Category:")
        for cat, count in sorted(results['markets']['by_category'].items(), key=lambda x: -x[1]):
            print(f"  {cat}: {count}")
    
    # Resolutions
    print("\n" + "-" * 70)
    print("HISTORICAL RESOLUTIONS (CRITICAL FOR VALUE STRATEGIES)")
    print("-" * 70)
    print(f"Total Resolved Markets: {results['resolutions'].get('total_resolved', 0)}")
    print(f"Resolution Rate: {results['resolutions'].get('resolution_rate', 0):.1f}%")
    
    if results['resolutions'].get('by_category'):
        print("\nResolved Markets by Category:")
        for cat, count in sorted(results['resolutions']['by_category'].items(), key=lambda x: -x[1]):
            print(f"  {cat}: {count}")
    
    # OHLCV
    print("\n" + "-" * 70)
    print("OHLCV PRICE DATA")
    print("-" * 70)
    print(f"Total OHLCV Bars: {results['ohlcv'].get('total_bars', 0):,}")
    
    if results['ohlcv'].get('by_timeframe'):
        print("\nBars by Timeframe:")
        for tf, count in sorted(results['ohlcv']['by_timeframe'].items()):
            print(f"  {tf}: {count:,}")
    
    if results['ohlcv'].get('earliest'):
        print(f"\nEarliest Data: {results['ohlcv']['earliest']}")
        print(f"Latest Data: {results['ohlcv']['latest']}")
        print(f"Time Span: {results['ohlcv']['days_span']} days")
    
    # Recommendations
    print("\n" + "=" * 70)
    print("RECOMMENDATIONS")
    print("=" * 70)
    
    if results['recommendations']:
        for rec in results['recommendations']:
            print(f"\n{rec}")
    else:
        print("\n✅ All data requirements met!")
    
    print("\n" + "=" * 70)
    
    # Strategy design implications
    print("\nSTRATEGY DESIGN IMPLICATIONS")
    print("=" * 70)
    
    resolved = results['resolutions'].get('total_resolved', 0)
    ohlcv_days = results['ohlcv'].get('days_span', 0)
    markets_with_data = results['markets'].get('with_ohlcv_data', 0)
    
    if resolved >= 100 and ohlcv_days >= 90 and markets_with_data >= 50:
        print("\n✅ CAN IMPLEMENT VALUE-BASED STRATEGIES")
        print("   - Sufficient historical resolutions for probability calibration")
        print("   - Sufficient OHLCV data for price analysis")
        print("   - Sufficient market coverage for diversification")
    elif resolved < 100:
        print("\n⚠️  CANNOT IMPLEMENT VALUE-BASED STRATEGIES YET")
        print("   - Need more historical resolutions to calibrate probability estimates")
        print("   - Consider simpler strategies that don't require resolution data")
        print("   - Or implement with fallback to market-implied probabilities")
    else:
        print("\n⚠️  LIMITED STRATEGY IMPLEMENTATION")
        print("   - Can implement basic value strategies")
        print("   - May need simplified approaches due to data limitations")
    
    print("\n" + "=" * 70 + "\n")


def main() -> None:
    """Main entry point."""
    try:
        # Initialize database if needed
        database = get_database()
        database.create_tables()
        
        print("\n📊 Analyzing data requirements for Value Hunter Agent...")
        results = analyze_data_requirements()
        print_analysis(results)
        
        # Save results
        import json
        output_file = Path(__file__).parent.parent / "VALUE_HUNTER_DATA_ANALYSIS.json"
        with open(output_file, "w") as f:
            json.dump(results, f, indent=2)
        print(f"💾 Results saved to: {output_file}\n")
        
    except Exception as e:
        logger.error("analysis_failed", error=str(e), exc_info=True)
        print(f"\n✗ Error analyzing data: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
