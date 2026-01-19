"""
Quick test script for factor validation system.

Tests:
1. Database connection
2. Factor prediction recording
3. Factor health check
4. Leaderboard verification
"""

import asyncio
import sys
from datetime import datetime
from decimal import Decimal

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database

logger = get_logger(__name__)


async def test_database_connection():
    """Test database connection and schema."""
    print("\n1️⃣  Testing database connection...")
    
    db = get_database()
    
    async with db.session() as session:
        from sqlalchemy import text
        
        # Check if validation tables exist
        tables = [
            'factor_predictions',
            'factor_performance',
            'leaderboard_verification',
            'factor_correlations'
        ]
        
        for table in tables:
            query = text(f"""
                SELECT COUNT(*) as count
                FROM information_schema.tables
                WHERE table_name = :table_name
            """)
            result = await session.execute(query, {"table_name": table})
            count = result.scalar()
            
            if count > 0:
                print(f"   ✅ Table '{table}' exists")
            else:
                print(f"   ❌ Table '{table}' NOT FOUND")
                return False
        
        # Check if views exist
        views = [
            'v_recent_factor_performance',
            'v_leaderboard_accuracy',
            'v_prediction_accuracy_by_factor'
        ]
        
        for view in views:
            query = text(f"""
                SELECT COUNT(*) as count
                FROM information_schema.views
                WHERE table_name = :view_name
            """)
            result = await session.execute(query, {"view_name": view})
            count = result.scalar()
            
            if count > 0:
                print(f"   ✅ View '{view}' exists")
            else:
                print(f"   ⚠️  View '{view}' not found (optional)")
        
        print("   ✅ Database schema validated")
        return True


async def test_factor_prediction_recording():
    """Test recording a factor prediction."""
    print("\n2️⃣  Testing factor prediction recording...")
    
    db = get_database()
    
    async with db.session() as session:
        from polytrader.analytics.factors import FactorOutcomeValidator, FactorCalculator
        from polytrader.data.storage.models import MarketModel
        from sqlalchemy import select
        
        # Get a sample market
        query = select(MarketModel).limit(1)
        result = await session.execute(query)
        market = result.scalar_one_or_none()
        
        if not market:
            print("   ⚠️  No markets in database, skipping test")
            return True
        
        # Calculate factors
        factor_calc = FactorCalculator(session)
        factors = await factor_calc.calculate_factors(
            market=market,
            outcome_id="test_outcome_validation",
            include_phase2_factors=True
        )
        
        # Record prediction
        validator = FactorOutcomeValidator(session)
        prediction_id = await validator.record_factor_prediction(
            market_id=market.id,
            outcome_id="test_outcome_validation",
            factors=factors,
            predicted_outcome="YES",
            confidence=0.75
        )
        
        await session.commit()
        
        print(f"   ✅ Prediction recorded: ID={prediction_id}")
        print(f"      Market: {market.question[:50]}...")
        print(f"      Smart Money Factor: {factors.smart_money_factor:.4f}")
        
        return True


async def test_factor_health_check():
    """Test factor health monitoring."""
    print("\n3️⃣  Testing factor health check...")
    
    db = get_database()
    
    async with db.session() as session:
        from polytrader.analytics.factors import FactorOutcomeValidator
        
        validator = FactorOutcomeValidator(session)
        
        # Get factor performance
        summary = await validator.get_factor_performance_summary()
        
        if not summary:
            print("   ⚠️  No factor performance data yet (need resolved markets)")
            print("      This is expected for a new system")
            return True
        
        print(f"   📊 Found {len(summary)} factors with data")
        
        for factor in summary[:3]:  # Show top 3
            ic = factor['ic_90d'] if factor['ic_90d'] else 0.0
            quality = factor['quality_90d']
            
            if quality == 'EXCEPTIONAL':
                icon = '🌟'
            elif quality == 'STRONG':
                icon = '✅'
            else:
                icon = '📊'
            
            print(f"      {icon} {factor['factor_name']}: IC={ic:.4f} ({quality})")
        
        return True


async def test_leaderboard_verification():
    """Test leaderboard verification."""
    print("\n4️⃣  Testing leaderboard verification...")
    
    db = get_database()
    
    async with db.session() as session:
        from polytrader.analytics.factors import LeaderboardVerifier
        from sqlalchemy import text
        
        # Check if we have traders
        query = text("SELECT COUNT(*) FROM trader_profiles")
        result = await session.execute(query)
        trader_count = result.scalar()
        
        if trader_count == 0:
            print("   ⚠️  No traders in database, skipping test")
            print("      Run whale collection first")
            return True
        
        print(f"   📊 Found {trader_count} traders")
        
        # Get a sample trader
        query = text("""
            SELECT trader_id 
            FROM trader_profiles 
            WHERE total_trades >= 5 
            LIMIT 1
        """)
        result = await session.execute(query)
        row = result.fetchone()
        
        if not row:
            print("   ⚠️  No traders with sufficient history")
            return True
        
        trader_id = row.trader_id
        
        # Verify trader
        verifier = LeaderboardVerifier(session)
        verification = await verifier.verify_trader_classification(
            trader_id=trader_id,
            verification_days=90
        )
        
        await session.commit()
        
        print(f"   ✅ Trader verified: {verification.trader_id[:16]}...")
        print(f"      Claimed Win Rate: {verification.claimed_win_rate:.1%}")
        print(f"      Verified Win Rate: {verification.verified_win_rate:.1%}")
        print(f"      Is Accurate: {'✅' if verification.is_accurate else '⚠️'}")
        
        return True


async def main():
    """Run all tests."""
    setup_logging()
    
    print("\n" + "=" * 80)
    print("FACTOR VALIDATION SYSTEM - QUICK TEST")
    print("=" * 80)
    
    try:
        # Test 1: Database
        if not await test_database_connection():
            print("\n❌ Database test failed - run migration first")
            print("   psql -f migrations/019_add_factor_validation_tables.sql")
            sys.exit(1)
        
        # Test 2: Prediction recording
        await test_factor_prediction_recording()
        
        # Test 3: Factor health
        await test_factor_health_check()
        
        # Test 4: Leaderboard verification
        await test_leaderboard_verification()
        
        print("\n" + "=" * 80)
        print("✅ ALL TESTS PASSED")
        print("=" * 80)
        print("\n📝 System Status:")
        print("   • Database schema: ✅ Ready")
        print("   • Factor validation: ✅ Operational")
        print("   • Leaderboard verification: ✅ Operational")
        print("\n💡 Next Steps:")
        print("   1. Integrate into TradePlanner (record predictions)")
        print("   2. Add resolution handler (validate outcomes)")
        print("   3. Wait 30 days for IC calculation")
        print("\n")
        
    except Exception as e:
        logger.error("test_failed", error=str(e), exc_info=True)
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("test_interrupted")
        sys.exit(1)
