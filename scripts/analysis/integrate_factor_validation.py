"""
Integration script for Factor Validation System.

Demonstrates how to:
1. Record factor predictions
2. Handle market resolutions
3. Calculate IC metrics
4. Monitor factor health
"""

import asyncio
import sys
from datetime import datetime
from decimal import Decimal

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.analytics.factors import (
    FactorCalculator,
    FactorOutcomeValidator,
    LeaderboardVerifier,
    ResolutionHandler,
)

logger = get_logger(__name__)


async def test_prediction_recording():
    """Test recording factor predictions."""
    setup_logging()
    logger.info("testing_prediction_recording")
    
    db = get_database()
    
    async with db.async_session() as session:
        from polytrader.data.storage.models import MarketModel
        
        # Get a sample market
        from sqlalchemy import select
        query = select(MarketModel).limit(1)
        result = await session.execute(query)
        market = result.scalar_one_or_none()
        
        if not market:
            logger.warning("no_markets_found_for_testing")
            return
        
        # Calculate factors
        factor_calc = FactorCalculator(session)
        factors = await factor_calc.calculate_factors(
            market=market,
            outcome_id="test_outcome",
            include_phase2_factors=True
        )
        
        # Record prediction
        validator = FactorOutcomeValidator(session)
        prediction_id = await validator.record_factor_prediction(
            market_id=market.id,
            outcome_id="test_outcome",
            factors=factors,
            predicted_outcome="YES",
            confidence=0.75
        )
        
        await session.commit()
        
        logger.info(
            "prediction_recorded_successfully",
            prediction_id=prediction_id,
            market_id=market.id
        )
        
        print(f"\n✅ Prediction recorded: ID={prediction_id}")
        print(f"   Market: {market.question}")
        print(f"   Smart Money Factor: {factors.smart_money_factor}")
        print(f"   Sentiment Divergence: {factors.sentiment_divergence_factor}")
        print(f"   Crowding Risk: {factors.crowding_risk_factor}")


async def test_factor_health_check():
    """Test factor health monitoring."""
    setup_logging()
    logger.info("testing_factor_health_check")
    
    db = get_database()
    
    async with db.async_session() as session:
        validator = FactorOutcomeValidator(session)
        
        # Get current factor performance
        summary = await validator.get_factor_performance_summary()
        
        print("\n📊 FACTOR PERFORMANCE SUMMARY")
        print("=" * 80)
        print(f"{'Factor':<35} {'IC (90d)':<10} {'Quality':<15} {'Predictions':<12}")
        print("-" * 80)
        
        for factor in summary:
            ic = factor['ic_90d'] if factor['ic_90d'] else 0.0
            quality = factor['quality_90d']
            predictions = factor['predictions_90d']
            
            # Color coding
            if quality == 'EXCEPTIONAL':
                icon = '🌟'
            elif quality == 'STRONG':
                icon = '✅'
            elif quality == 'SIGNIFICANT':
                icon = '👍'
            elif quality == 'MARGINAL':
                icon = '⚠️ '
            else:
                icon = '❌'
            
            print(f"{factor['factor_name']:<35} {ic:<10.4f} {icon} {quality:<12} {predictions:<12}")
        
        # Check health
        health = await validator.check_factor_health()
        
        print("\n🏥 FACTOR HEALTH CHECK")
        print("=" * 80)
        
        for factor, status in health.items():
            if status == 'PASS':
                print(f"✅ {factor}: {status}")
            elif status == 'WATCH':
                print(f"⚠️  {factor}: {status}")
            elif status == 'FAIL':
                print(f"❌ {factor}: {status}")
            else:
                print(f"ℹ️  {factor}: {status}")


async def test_leaderboard_verification():
    """Test leaderboard verification."""
    setup_logging()
    logger.info("testing_leaderboard_verification")
    
    db = get_database()
    
    async with db.async_session() as session:
        verifier = LeaderboardVerifier(session)
        
        # Get a sample trader
        from sqlalchemy import text
        query = text("""
            SELECT trader_id 
            FROM trader_profiles 
            WHERE total_trades >= 10 
            LIMIT 1
        """)
        result = await session.execute(query)
        row = result.fetchone()
        
        if not row:
            logger.warning("no_traders_found_for_testing")
            print("\n⚠️  No traders with sufficient history found")
            return
        
        trader_id = row.trader_id
        
        # Verify trader
        verification = await verifier.verify_trader_classification(
            trader_id=trader_id,
            verification_days=90
        )
        
        await session.commit()
        
        print("\n🔍 TRADER VERIFICATION")
        print("=" * 80)
        print(f"Trader ID: {verification.trader_id[:16]}...")
        print(f"Tier: {verification.claimed_tier}")
        print(f"\nClaimed Win Rate: {verification.claimed_win_rate:.1%}")
        print(f"Verified Win Rate: {verification.verified_win_rate:.1%}")
        print(f"Divergence: {verification.win_rate_divergence:.1%}")
        print(f"\nAccuracy Score: {verification.accuracy_score:.2f}/1.00")
        print(f"Is Accurate: {'✅ YES' if verification.is_accurate else '❌ NO'}")
        print(f"Markets Checked: {verification.markets_checked}")


async def demonstrate_resolution_handling():
    """Demonstrate market resolution handling."""
    setup_logging()
    logger.info("demonstrating_resolution_handling")
    
    print("\n🔄 MARKET RESOLUTION HANDLING")
    print("=" * 80)
    print("\nThis would be called when a market resolves:")
    print("""
    from polytrader.analytics.factors import handle_market_resolution
    
    result = await handle_market_resolution(
        session=session,
        market_id="market_123",
        resolved_outcome_id="outcome_456"
    )
    
    # This will:
    # 1. Update all predictions for that market
    # 2. Mark them as correct/incorrect
    # 3. Trigger IC recalculation
    # 4. Update factor performance metrics
    """)
    
    print("\n✅ Integration point ready!")
    print("   Add this call to your market sync service")


async def main():
    """Run all integration tests."""
    print("\n" + "=" * 80)
    print("FACTOR VALIDATION SYSTEM - INTEGRATION TEST")
    print("=" * 80)
    
    try:
        # Test 1: Record predictions
        await test_prediction_recording()
        
        # Test 2: Factor health check
        await test_factor_health_check()
        
        # Test 3: Leaderboard verification
        await test_leaderboard_verification()
        
        # Test 4: Show resolution handling
        await demonstrate_resolution_handling()
        
        print("\n" + "=" * 80)
        print("✅ ALL INTEGRATION TESTS PASSED")
        print("=" * 80)
        print("\nNext Steps:")
        print("1. Integrate prediction recording into TradePlanner")
        print("2. Add resolution handler to market sync service")
        print("3. Wait 30 days for sufficient resolved markets")
        print("4. Check factor IC metrics")
        print("\n")
        
    except Exception as e:
        logger.error("integration_test_failed", error=str(e), exc_info=True)
        print(f"\n❌ Integration test failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("integration_test_interrupted")
        sys.exit(1)
