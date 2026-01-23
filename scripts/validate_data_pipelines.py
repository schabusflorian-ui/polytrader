#!/usr/bin/env python3
"""
Comprehensive Data Pipeline Validation

Validates all data pipelines (OHLCV, orderbook, whale tracking, market metadata)
and generates a data availability matrix report.

Usage:
    python scripts/validate_data_pipelines.py
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import (
    MarketRepository,
    OutcomeRepository,
    OHLCVBarRepository,
    OrderbookSnapshotRepository,
)
from sqlalchemy import func, and_

setup_logging()
logger = get_logger(__name__)


def validate_data_pipelines():
    """Validate all data pipelines and generate report."""
    
    print("=" * 80)
    print("DATA PIPELINE VALIDATION REPORT")
    print("=" * 80)
    print(f"Generated: {datetime.utcnow().isoformat()}Z\n")
    
    database = get_database()
    
    with database.session() as session:
        # 1. Market Metadata Validation
        print("📊 MARKET METADATA VALIDATION")
        print("-" * 80)
        market_repo = MarketRepository(session)
        
        # Get market counts
        from polytrader.data.storage.models import MarketModel
        total_markets = session.query(func.count(MarketModel.id)).scalar()
        open_markets = session.query(func.count(MarketModel.id)).filter(
            MarketModel.status == "open"
        ).scalar()
        
        # Check required fields
        markets_with_liquidity = session.query(func.count(MarketModel.id)).filter(
            and_(
                MarketModel.liquidity.isnot(None),
                MarketModel.liquidity > 0
            )
        ).scalar()
        
        markets_with_volume = session.query(func.count(MarketModel.id)).filter(
            and_(
                MarketModel.volume_24h.isnot(None),
                MarketModel.volume_24h > 0
            )
        ).scalar()
        
        markets_with_end_date = session.query(func.count(MarketModel.id)).filter(
            MarketModel.end_date.isnot(None)
        ).scalar()
        
        print(f"Total Markets: {total_markets:,}")
        print(f"Open Markets: {open_markets:,}")
        print(f"Markets with Liquidity: {markets_with_liquidity:,} ({markets_with_liquidity/total_markets*100:.1f}%)")
        print(f"Markets with Volume (24h): {markets_with_volume:,} ({markets_with_volume/total_markets*100:.1f}%)")
        print(f"Markets with End Date: {markets_with_end_date:,} ({markets_with_end_date/total_markets*100:.1f}%)")
        
        # Sample markets
        sample_markets = session.query(MarketModel).filter(
            MarketModel.status == "open"
        ).limit(10).all()
        
        print(f"\nSample Open Markets:")
        for i, market in enumerate(sample_markets[:5], 1):
            print(f"  {i}. {market.question[:60]}")
            print(f"     ID: {market.id[:16]}...")
            print(f"     Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
            print(f"     Volume 24h: ${float(market.volume_24h) if market.volume_24h else 0:,.2f}")
        
        print()
        
        # 2. OHLCV Data Validation
        print("📈 OHLCV DATA VALIDATION")
        print("-" * 80)
        ohlcv_repo = OHLCVBarRepository(session)
        
        from polytrader.data.storage.models import OHLCVBarModel
        
        total_bars = session.query(func.count(OHLCVBarModel.id)).scalar()
        
        # Recent bars (last hour)
        one_hour_ago = datetime.utcnow() - timedelta(hours=1)
        recent_bars = session.query(func.count(OHLCVBarModel.id)).filter(
            OHLCVBarModel.timestamp >= one_hour_ago
        ).scalar()
        
        # Markets with OHLCV data
        markets_with_ohlcv = session.query(
            func.count(func.distinct(OHLCVBarModel.market_id))
        ).scalar()
        
        # Outcomes with OHLCV data
        outcomes_with_ohlcv = session.query(
            func.count(func.distinct(OHLCVBarModel.outcome_id))
        ).scalar()
        
        # Most recent bar
        most_recent = session.query(func.max(OHLCVBarModel.timestamp)).scalar()
        
        # Timeframe distribution
        timeframe_counts = session.query(
            OHLCVBarModel.timeframe,
            func.count(OHLCVBarModel.id)
        ).group_by(OHLCVBarModel.timeframe).all()
        
        print(f"Total OHLCV Bars: {total_bars:,}")
        print(f"Recent Bars (last hour): {recent_bars:,}")
        print(f"Markets with OHLCV: {markets_with_ohlcv:,}")
        print(f"Outcomes with OHLCV: {outcomes_with_ohlcv:,}")
        if most_recent:
            age_minutes = (datetime.utcnow() - most_recent).total_seconds() / 60
            print(f"Most Recent Bar: {most_recent} ({age_minutes:.1f} minutes ago)")
        else:
            print(f"Most Recent Bar: None (no data)")
        
        print(f"\nTimeframe Distribution:")
        for timeframe, count in timeframe_counts:
            print(f"  {timeframe}: {count:,} bars")
        
        # Check data completeness
        bars_with_all_fields = session.query(func.count(OHLCVBarModel.id)).filter(
            and_(
                OHLCVBarModel.open.isnot(None),
                OHLCVBarModel.high.isnot(None),
                OHLCVBarModel.low.isnot(None),
                OHLCVBarModel.close.isnot(None),
                OHLCVBarModel.volume.isnot(None)
            )
        ).scalar()
        
        print(f"\nBars with Complete Data (O,H,L,C,V): {bars_with_all_fields:,} ({bars_with_all_fields/total_bars*100:.1f}% of total)")
        
        print()
        
        # 3. Orderbook Data Validation
        print("📖 ORDERBOOK DATA VALIDATION")
        print("-" * 80)
        
        from polytrader.data.storage.models import OrderbookSnapshotModel
        
        total_snapshots = session.query(func.count(OrderbookSnapshotModel.id)).scalar()
        
        # Recent snapshots (last hour)
        recent_snapshots = session.query(func.count(OrderbookSnapshotModel.id)).filter(
            OrderbookSnapshotModel.timestamp >= one_hour_ago
        ).scalar()
        
        # Markets with orderbook data
        markets_with_orderbook = session.query(
            func.count(func.distinct(OrderbookSnapshotModel.market_id))
        ).scalar()
        
        # Most recent snapshot
        most_recent_ob = session.query(func.max(OrderbookSnapshotModel.timestamp)).scalar()
        
        print(f"Total Orderbook Snapshots: {total_snapshots:,}")
        print(f"Recent Snapshots (last hour): {recent_snapshots:,}")
        print(f"Markets with Orderbook: {markets_with_orderbook:,}")
        if most_recent_ob:
            age_minutes = (datetime.utcnow() - most_recent_ob).total_seconds() / 60
            print(f"Most Recent Snapshot: {most_recent_ob} ({age_minutes:.1f} minutes ago)")
        else:
            print(f"Most Recent Snapshot: None (no data)")
        
        print()
        
        # 4. Whale/Trader Data Validation
        print("🐋 WHALE/TRADER DATA VALIDATION")
        print("-" * 80)
        
        # Check for trader_profiles table
        from sqlalchemy import inspect
        inspector = inspect(session.bind)
        tables = inspector.get_table_names()
        
        has_trader_profiles = 'trader_profiles' in tables
        
        if has_trader_profiles:
            from polytrader.data.storage.trader_models import TraderProfileModel
            
            total_traders = session.query(func.count(TraderProfileModel.id)).scalar()
            
            # Active traders (recent activity)
            thirty_days_ago = datetime.utcnow() - timedelta(days=30)
            active_traders = session.query(
                func.count(func.distinct(TraderProfileModel.id))
            ).filter(
                TraderProfileModel.last_activity >= thirty_days_ago
            ).scalar() if hasattr(TraderProfileModel, 'last_activity') else total_traders
            
            print(f"Total Traders Tracked: {total_traders:,}")
            print(f"Active Traders (30d): {active_traders:,}")
        else:
            print("Trader Profiles Table: Not found")
            print("Status: Whale tracking not set up")
        
        print()
        
        # 5. Outcome Data Validation
        print("🎯 OUTCOME DATA VALIDATION")
        print("-" * 80)
        
        from polytrader.data.storage.models import OutcomeModel
        
        total_outcomes = session.query(func.count(OutcomeModel.id)).scalar()
        
        # Outcomes with prices
        outcomes_with_prices = session.query(func.count(OutcomeModel.id)).filter(
            OutcomeModel.price.isnot(None)
        ).scalar()
        
        # Outcomes with CLOB token IDs
        outcomes_with_tokens = session.query(func.count(OutcomeModel.id)).filter(
            OutcomeModel.clob_token_id.isnot(None)
        ).scalar()
        
        print(f"Total Outcomes: {total_outcomes:,}")
        print(f"Outcomes with Prices: {outcomes_with_prices:,} ({outcomes_with_prices/total_outcomes*100:.1f}%)")
        print(f"Outcomes with CLOB Token IDs: {outcomes_with_tokens:,} ({outcomes_with_tokens/total_outcomes*100:.1f}%)")
        
        print()
        
        # 6. Data Availability Matrix
        print("📋 DATA AVAILABILITY MATRIX")
        print("-" * 80)
        
        # Get sample of open markets
        open_markets_sample = session.query(MarketModel).filter(
            MarketModel.status == "open"
        ).limit(20).all()
        
        print(f"\nSample of 20 Open Markets:")
        print(f"{'Market ID':<20} {'OHLCV':<8} {'Orderbook':<10} {'Liquidity':<12} {'Volume 24h':<12}")
        print("-" * 80)
        
        for market in open_markets_sample:
            market_id_short = market.id[:16] + "..."
            
            # Check OHLCV
            has_ohlcv = session.query(func.count(OHLCVBarModel.id)).filter(
                OHLCVBarModel.market_id == market.id
            ).scalar() > 0
            
            # Check orderbook
            has_orderbook = session.query(func.count(OrderbookSnapshotModel.id)).filter(
                OrderbookSnapshotModel.market_id == market.id
            ).scalar() > 0
            
            liquidity_str = f"${float(market.liquidity):,.0f}" if market.liquidity else "N/A"
            volume_str = f"${float(market.volume_24h):,.0f}" if market.volume_24h else "N/A"
            
            print(f"{market_id_short:<20} {'✅' if has_ohlcv else '❌':<8} {'✅' if has_orderbook else '❌':<10} {liquidity_str:<12} {volume_str:<12}")
        
        print()
        
        # 7. Summary & Recommendations
        print("📊 SUMMARY & RECOMMENDATIONS")
        print("-" * 80)
        
        issues = []
        recommendations = []
        
        # Check OHLCV coverage
        if markets_with_ohlcv < open_markets * 0.5:
            issues.append(f"Low OHLCV coverage: Only {markets_with_ohlcv}/{open_markets} markets have OHLCV data")
            recommendations.append("Run OHLCV collection: python scripts/start_realtime_collection.py")
        
        if recent_bars == 0:
            issues.append("No recent OHLCV bars (last hour)")
            recommendations.append("Check OHLCV collection process: ps aux | grep start_realtime_collection")
        
        # Check orderbook coverage
        if markets_with_orderbook < open_markets * 0.1:
            issues.append(f"Low orderbook coverage: Only {markets_with_orderbook}/{open_markets} markets have orderbook data")
            recommendations.append("Enable orderbook collection if needed for strategies")
        
        # Check liquidity data
        if markets_with_liquidity < open_markets * 0.8:
            issues.append(f"Missing liquidity data: {open_markets - markets_with_liquidity} markets without liquidity")
            recommendations.append("Update market metadata from API")
        
        if issues:
            print("\n⚠️  ISSUES FOUND:")
            for issue in issues:
                print(f"  - {issue}")
        else:
            print("\n✅ No critical issues found")
        
        if recommendations:
            print("\n💡 RECOMMENDATIONS:")
            for rec in recommendations:
                print(f"  - {rec}")
        
        print()
        print("=" * 80)
        print("Validation Complete")
        print("=" * 80)


if __name__ == "__main__":
    try:
        validate_data_pipelines()
    except Exception as e:
        logger.error("validation_failed", error=str(e), exc_info=True)
        print(f"\n❌ Validation failed: {e}")
        sys.exit(1)
