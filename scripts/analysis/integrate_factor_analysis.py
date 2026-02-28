#!/usr/bin/env python3
"""
Factor Analysis Integration Script

Connects factor analysis with existing Polytrader systems:
1. Calculate factors for all markets with data
2. Store results in database
3. Generate factor reports
4. Integrate with existing strategies
"""

import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select, text
from polytrader.analytics.factors import FactorCalculator
from polytrader.analytics.factors.pca_discovery import PCAFactorDiscovery
from polytrader.analytics.factors.regression_engine import FactorRegressionEngine
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OHLCVBarModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


async def calculate_and_store_factors(min_liquidity: float = 100.0):
    """
    Calculate factors for all active markets and store in database.
    """
    logger.info("starting_factor_calculation", min_liquidity=min_liquidity)
    
        db = get_database()
        async with db.async_session() as session:
        calculator = FactorCalculator(session)
        
        # Calculate factors
        reference_date = datetime.now(timezone.utc)
        factors_dict = await calculator.calculate_all_factors(
            reference_date=reference_date,
            min_liquidity=min_liquidity,
        )
        
        if len(factors_dict) == 0:
            logger.warning("no_markets_found", min_liquidity=min_liquidity)
            return
        
        logger.info(
            "factors_calculated",
            market_count=len(factors_dict),
            reference_date=reference_date.isoformat(),
        )
        
        # Store in database
        stored_count = await calculator.store_factors(factors_dict, reference_date)
        
        logger.info("factors_stored", stored_count=stored_count)
        
        # Print summary
        print(f"\n✅ Factor Calculation Complete")
        print(f"   Markets processed: {len(factors_dict)}")
        print(f"   Records stored: {stored_count}")
        print(f"   Reference date: {reference_date.isoformat()}")
        
        # Show top markets by composite score
        sorted_markets = sorted(
            factors_dict.items(),
            key=lambda x: x[1].composite_score or 0,
            reverse=True,
        )[:10]
        
        print(f"\n📊 Top 10 Markets by Composite Score:")
        for market_id, factors in sorted_markets:
            if factors.composite_score:
                print(f"   {market_id[:20]:20s} - Score: {factors.composite_score:5.1f}")


async def check_data_requirements():
    """
    Check if we have sufficient data for factor analysis.
    """
        db = get_database()
        async with db.async_session() as session:
        # Check market count
        result = await session.execute(select(MarketModel))
        markets = result.scalars().all()
        
        # Check OHLCV data
        query = text("""
            SELECT 
                COUNT(DISTINCT market_id) as markets_with_bars,
                COUNT(*) as total_bars,
                COUNT(DISTINCT DATE(timestamp)) as distinct_dates,
                MIN(timestamp) as earliest,
                MAX(timestamp) as latest
            FROM ohlcv_bars
        """)
        result = await session.execute(query)
        ohlcv_stats = result.fetchone()
        
        print(f"\n📊 Data Requirements Check")
        print(f"   Total markets: {len(markets)}")
        print(f"   Markets with OHLCV: {ohlcv_stats.markets_with_bars}")
        print(f"   Total OHLCV bars: {ohlcv_stats.total_bars}")
        print(f"   Distinct dates: {ohlcv_stats.distinct_dates}")
        print(f"   Date range: {ohlcv_stats.earliest} to {ohlcv_stats.latest}")
        
        # Requirements analysis
        print(f"\n⚠️  Factor Analysis Requirements:")
        
        sufficient = True
        
        if ohlcv_stats.markets_with_bars < 50:
            print(f"   ❌ Need 50+ markets with OHLCV (have {ohlcv_stats.markets_with_bars})")
            sufficient = False
        else:
            print(f"   ✅ Markets: {ohlcv_stats.markets_with_bars} (sufficient)")
        
        if ohlcv_stats.distinct_dates < 7:
            print(f"   ⚠️  Need 7+ days for momentum (have {ohlcv_stats.distinct_dates})")
            print(f"      → Can calculate: liquidity, volume, time-to-close, categories")
            print(f"      → Cannot calculate yet: momentum, volatility")
        else:
            print(f"   ✅ Days: {ohlcv_stats.distinct_dates} (sufficient)")
        
        if ohlcv_stats.distinct_dates < 30:
            print(f"   ⚠️  Need 30+ days for regression (have {ohlcv_stats.distinct_dates})")
        else:
            print(f"   ✅ Regression: {ohlcv_stats.distinct_dates} days (sufficient)")
        
        return {
            'sufficient_for_basic': len(markets) >= 10,
            'sufficient_for_momentum': ohlcv_stats.distinct_dates >= 7,
            'sufficient_for_regression': ohlcv_stats.distinct_dates >= 30,
            'sufficient_for_pca': ohlcv_stats.markets_with_bars >= 50,
        }


async def generate_factor_report():
    """
    Generate a comprehensive factor report from stored data.
    """
        db = get_database()
        async with db.async_session() as session:
        query = text("""
            SELECT 
                market_id,
                score_date,
                liquidity_factor,
                volume_factor,
                time_to_close_factor,
                momentum_factor,
                volatility_factor,
                category_politics,
                category_crypto,
                category_sports,
                composite_score,
                liquidity_percentile,
                volume_percentile,
                momentum_percentile
            FROM market_factor_scores
            WHERE score_date = (SELECT MAX(score_date) FROM market_factor_scores)
            ORDER BY composite_score DESC NULLS LAST
            LIMIT 20
        """)
        
        result = await session.execute(query)
        rows = result.fetchall()
        
        if len(rows) == 0:
            print("\n❌ No factor scores found. Run calculation first.")
            return
        
        print(f"\n📊 Factor Analysis Report")
        print(f"   Date: {rows[0].score_date}")
        print(f"   Markets analyzed: {len(rows)}")
        print(f"\n{'Market ID':<25} {'Composite':<10} {'Liq%':<8} {'Vol%':<8} {'Mom%':<8} {'Category':<10}")
        print(f"{'='*80}")
        
        for row in rows:
            category = "Politics" if row.category_politics else (
                "Crypto" if row.category_crypto else (
                "Sports" if row.category_sports else "Other"
            ))
            
            composite = f"{row.composite_score:.1f}" if row.composite_score else "N/A"
            liq_pct = f"{row.liquidity_percentile:.1f}" if row.liquidity_percentile else "N/A"
            vol_pct = f"{row.volume_percentile:.1f}" if row.volume_percentile else "N/A"
            mom_pct = f"{row.momentum_percentile:.1f}" if row.momentum_percentile else "N/A"
            
            print(f"{row.market_id[:24]:<25} {composite:<10} {liq_pct:<8} {vol_pct:<8} {mom_pct:<8} {category:<10}")


async def integrate_with_strategies():
    """
    Show how to integrate factor analysis with existing strategies.
    """
    print(f"\n🔗 Integration Points with Existing Strategies:")
    print(f"\n1. Strategy Selection (Use factor-adjusted alpha)")
    print(f"   - Identify strategies with genuine alpha vs factor exposure")
    print(f"   - Filter out strategies that just capture market beta")
    
    print(f"\n2. Portfolio Construction (Use factor exposures)")
    print(f"   - Monitor portfolio factor tilts")
    print(f"   - Ensure diversification across factors")
    print(f"   - Avoid concentration in single factors")
    
    print(f"\n3. Risk Management (Use factor attribution)")
    print(f"   - Attribute P&L to factor exposures")
    print(f"   - Set factor exposure limits")
    print(f"   - Hedge unwanted factor exposures")
    
    print(f"\n4. Market Selection (Use factor scores)")
    print(f"   - Select markets with desired characteristics")
    print(f"   - Avoid crowded factor bets")
    print(f"   - Find unique alpha opportunities")


async def main():
    """Main integration workflow."""
    print(f"=" * 80)
    print(f"  Factor Analysis Integration")
    print(f"=" * 80)
    
    # Step 1: Check data requirements
    requirements = await check_data_requirements()
    
    # Step 2: Calculate factors if we have basic data
    if requirements['sufficient_for_basic']:
        print(f"\n{'='*80}")
        await calculate_and_store_factors(min_liquidity=100.0)
    else:
        print(f"\n⚠️  Insufficient data for factor calculation.")
        print(f"   Need at least 10 markets in database.")
        return
    
    # Step 3: Generate report
    print(f"\n{'='*80}")
    await generate_factor_report()
    
    # Step 4: Show integration points
    print(f"\n{'='*80}")
    await integrate_with_strategies()
    
    # Step 5: Next steps
    print(f"\n{'='*80}")
    print(f"\n📋 Next Steps:")
    
    if not requirements['sufficient_for_momentum']:
        print(f"   1. ⏳ Wait for 7+ days of data to calculate momentum/volatility")
        print(f"      Current: {await get_days_of_data()} days")
    
    if not requirements['sufficient_for_regression']:
        print(f"   2. ⏳ Wait for 30+ days of data for factor regression")
    
    if not requirements['sufficient_for_pca']:
        print(f"   3. ⏳ Need 50+ markets with OHLCV for PCA analysis")
    
    print(f"\n   4. ✅ Set up weekly factor updates (via scheduler)")
    print(f"   5. ✅ Integrate with strategy evaluation")
    print(f"   6. ✅ Build factor-based portfolio construction")
    
    print(f"\n{'='*80}")


async def get_days_of_data():
    """Get number of distinct days of OHLCV data."""
        db = get_database()
        async with db.async_session() as session:
        query = text("SELECT COUNT(DISTINCT DATE(timestamp)) FROM ohlcv_bars")
        result = await session.execute(query)
        return result.scalar()


if __name__ == "__main__":
    asyncio.run(main())
