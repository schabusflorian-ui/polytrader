#!/usr/bin/env python3
"""
Calculate Information Coefficient (IC) for factors using historical resolution data.

Uses backfilled resolution data to validate factor effectiveness immediately
instead of waiting 30 days for new predictions.

Usage:
    python scripts/calculate_factor_ic.py
    
    # With specific minimum sample size
    python scripts/calculate_factor_ic.py --min-predictions 30
"""

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database

setup_logging()
logger = get_logger(__name__)


async def calculate_ic_from_resolutions(min_predictions: int = 30) -> dict:
    """
    Calculate IC for all factors using backfilled resolution data.
    
    Strategy:
    1. Find all resolved markets in database
    2. For each resolved market, retroactively calculate factors
    3. "Predict" outcome based on factors
    4. Compare to actual outcome
    5. Calculate IC (Spearman correlation)
    
    Args:
        min_predictions: Minimum predictions needed for IC calculation
        
    Returns:
        Dictionary with IC results for each factor
    """
    from polytrader.analytics.factors import FactorOutcomeValidator
    
    db = get_database()
    
    results = {
        "resolved_markets": 0,
        "predictions_generated": 0,
        "factors_validated": 0,
        "ic_results": {},
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    
    try:
        async with db.async_session() as session:
            # Step 1: Check how many resolved markets we have
            from sqlalchemy import text
            
            resolved_query = text("""
                SELECT COUNT(*) as resolved_count
                FROM markets
                WHERE resolved_outcome_id IS NOT NULL
                  AND status = 'resolved'
            """)
            
            result = await session.execute(resolved_query)
            resolved_count = result.scalar()
            results["resolved_markets"] = resolved_count
            
            logger.info(
                "resolved_markets_found",
                count=resolved_count
            )
            
            if resolved_count == 0:
                logger.warning("no_resolved_markets_found")
                print("\n⚠️  No resolved markets found in database!")
                print("   Run: python scripts/backfill_market_resolutions.py")
                return results
            
            # Step 2: For each resolved market, generate retroactive prediction
            # This would require historical price data at the time before resolution
            # For now, let's check if we already have factor_predictions
            
            existing_predictions_query = text("""
                SELECT COUNT(*) as prediction_count
                FROM factor_predictions
                WHERE resolved_at IS NOT NULL
            """)
            
            result = await session.execute(existing_predictions_query)
            prediction_count = result.scalar()
            results["predictions_generated"] = prediction_count
            
            logger.info(
                "existing_predictions_found",
                count=prediction_count
            )
            
            if prediction_count < min_predictions:
                logger.warning(
                    "insufficient_predictions",
                    have=prediction_count,
                    need=min_predictions
                )
                print(f"\n⚠️  Insufficient predictions: {prediction_count}/{min_predictions}")
                print("   Need to generate factor predictions for resolved markets")
                print("   This requires historical price data at prediction time")
                return results
            
            # Step 3: Calculate IC using existing validator
            validator = FactorOutcomeValidator(session)
            
            logger.info("calculating_factor_ic")
            
            # Update all factor performance metrics
            ic_by_factor = await validator.update_all_factor_performance()
            
            # Get factor health
            health = await validator.check_factor_health()
            
            # Get detailed summary
            summary = await validator.get_factor_performance_summary()
            
            results["factors_validated"] = len(ic_by_factor)
            results["ic_results"] = {
                factor_name: {
                    "ic": validation.ic,
                    "p_value": validation.p_value,
                    "win_rate": validation.win_rate,
                    "predictions": validation.predictions,
                    "quality": validation.quality
                }
                for factor_name, validation in ic_by_factor.items()
            }
            results["health"] = health
            results["summary"] = summary
            
            logger.info(
                "ic_calculation_complete",
                factors_validated=len(ic_by_factor)
            )
            
            return results
            
    except Exception as e:
        logger.error(
            "ic_calculation_failed",
            error=str(e),
            exc_info=True
        )
        raise


def print_results(results: dict) -> None:
    """Print IC calculation results."""
    print("\n" + "=" * 80)
    print("FACTOR VALIDATION RESULTS - INFORMATION COEFFICIENT ANALYSIS")
    print("=" * 80)
    print(f"Timestamp: {results['timestamp']}")
    print(f"Resolved Markets: {results['resolved_markets']}")
    print(f"Predictions with Outcomes: {results['predictions_generated']}")
    print(f"Factors Validated: {results['factors_validated']}")
    print("=" * 80)
    
    if not results.get('ic_results'):
        print("\n⚠️  No IC results available")
        print("   Possible reasons:")
        print("   1. No resolved markets in database")
        print("   2. No factor predictions recorded")
        print("   3. Insufficient sample size (need 30+ predictions)")
        print("\n💡 Next Steps:")
        print("   1. Run: python scripts/backfill_market_resolutions.py")
        print("   2. Ensure factor predictions are being recorded")
        print("   3. Re-run this script")
        return
    
    print("\n📊 FACTOR INFORMATION COEFFICIENTS (90-Day)")
    print("-" * 80)
    print(f"{'Factor':<35} {'IC':<10} {'p-value':<10} {'Win Rate':<10} {'Quality':<15}")
    print("-" * 80)
    
    for factor_name, ic_data in results['ic_results'].items():
        ic = ic_data['ic']
        p_value = ic_data['p_value']
        win_rate = ic_data['win_rate']
        quality = ic_data['quality']
        
        # Format with color indicators
        if quality == 'EXCEPTIONAL':
            icon = '🌟'
        elif quality == 'STRONG':
            icon = '✅'
        elif quality == 'SIGNIFICANT':
            icon = '✓'
        elif quality == 'MARGINAL':
            icon = '⚠️ '
        else:
            icon = '❌'
        
        print(f"{factor_name:<35} {ic:<10.4f} {p_value:<10.4f} {win_rate:<10.2%} {icon} {quality:<12}")
    
    print("-" * 80)
    
    # Health summary
    if results.get('health'):
        print("\n🏥 FACTOR HEALTH CHECK")
        print("-" * 80)
        
        pass_count = sum(1 for status in results['health'].values() if status == 'PASS')
        watch_count = sum(1 for status in results['health'].values() if status == 'WATCH')
        fail_count = sum(1 for status in results['health'].values() if status == 'FAIL')
        
        print(f"✅ PASS: {pass_count} factors (IC ≥ 0.05, p < 0.05)")
        print(f"⚠️  WATCH: {watch_count} factors (IC = 0.03-0.05)")
        print(f"❌ FAIL: {fail_count} factors (IC < 0.03)")
        print("-" * 80)
        
        for factor, status in results['health'].items():
            if status == 'PASS':
                print(f"✅ {factor}: {status}")
            elif status == 'WATCH':
                print(f"⚠️  {factor}: {status}")
            elif status == 'FAIL':
                print(f"❌ {factor}: {status}")
            else:
                print(f"ℹ️  {factor}: {status}")
    
    print("\n" + "=" * 80)
    
    # Interpretation
    print("\n📖 INTERPRETATION")
    print("-" * 80)
    print("IC (Information Coefficient) measures factor predictiveness:")
    print("  • IC ≥ 0.15: EXCEPTIONAL (top 1% of factors)")
    print("  • IC ≥ 0.10: STRONG (institutional-grade)")
    print("  • IC ≥ 0.05: SIGNIFICANT (deployable) ✅")
    print("  • IC ≥ 0.03: MARGINAL (watch closely) ⚠️")
    print("  • IC < 0.03: WEAK (not predictive) ❌")
    print("=" * 80)
    
    # Recommendations
    pass_factors = [f for f, s in results.get('health', {}).items() if s == 'PASS']
    
    if len(pass_factors) >= 3:
        print("\n✅ SUCCESS: Factor validation PASSED!")
        print(f"   {len(pass_factors)} factors are statistically significant")
        print("   Your whale factors are working! 🎉")
    elif len(pass_factors) > 0:
        print(f"\n⚠️  PARTIAL SUCCESS: {len(pass_factors)} factor(s) passed")
        print("   Some factors working, others need improvement")
    else:
        print("\n❌ No factors passed validation")
        print("   May need more data or factor refinement")
    
    print()


async def main_async():
    """Async main entry point."""
    parser = argparse.ArgumentParser(
        description="Calculate IC for factors using historical resolution data"
    )
    parser.add_argument(
        "--min-predictions",
        type=int,
        default=30,
        help="Minimum predictions needed for IC calculation (default: 30)"
    )
    
    args = parser.parse_args()
    
    try:
        # Calculate IC
        results = await calculate_ic_from_resolutions(
            min_predictions=args.min_predictions
        )
        
        # Print results
        print_results(results)
        
        return 0
        
    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        logger.error("calculation_failed", error=str(e), exc_info=True)
        return 1


def main():
    """Main entry point."""
    return asyncio.run(main_async())


if __name__ == "__main__":
    sys.exit(main())
