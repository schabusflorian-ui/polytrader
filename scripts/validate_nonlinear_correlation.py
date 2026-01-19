"""
Validation script for non-linear correlation detection.

Compares Pearson (linear) vs Mutual Information (non-linear) to identify
markets with non-linear dependencies.
"""

import asyncio
from datetime import datetime, timedelta
from decimal import Decimal
import argparse
import json

import numpy as np

from polytrader.core.logging import get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.risk.polymarket.kelly.nonlinear_correlation import NonLinearCorrelationEstimator
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


async def validate_nonlinear_correlation(
    lookback_days: int = 30,
    min_markets: int = 10,
    output_file: str = "nonlinear_correlation_validation.json",
):
    """
    Validate non-linear correlation detection.
    
    Args:
        lookback_days: Days of price history to analyze.
        min_markets: Minimum markets needed for validation.
        output_file: Output JSON file.
    """
    logger.info(
        "starting_nonlinear_correlation_validation",
        lookback_days=lookback_days,
    )
    
    database = get_database()
    config = KellyConfig()
    
    # Initialize estimators
    nonlinear_estimator = NonLinearCorrelationEstimator(
        n_neighbors=3,
        min_observations=20,
    )
    
    linear_estimator = CorrelationEstimator(config, database=database)
    
    # Get markets with price history
    with database.session() as session:
        market_repo = MarketRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Get all open markets
        markets_models = market_repo.get_all_open_markets()
        
        if len(markets_models) < min_markets:
            logger.error(
                "insufficient_markets",
                found=len(markets_models),
                required=min_markets,
            )
            return
        
        # Get price history
        since = datetime.utcnow() - timedelta(days=lookback_days)
        market_ids = [m.id for m in markets_models[:50]]  # Limit to 50 for performance
        
        prices_by_market = ohlcv_repo.get_recent_prices_for_markets(
            market_ids=market_ids,
            hours=lookback_days * 24,
            timeframe="1h",
        )
        
        # Filter markets with sufficient data
        valid_markets = []
        returns_by_market = {}
        
        for market_id, prices in prices_by_market.items():
            if len(prices) >= 20:
                # Calculate returns
                returns = []
                for i in range(1, len(prices)):
                    p_prev = float(prices[i-1][1])
                    p_curr = float(prices[i][1])
                    if p_prev > 0 and p_curr > 0:
                        ret = np.log(p_curr / p_prev)
                        returns.append(ret)
                
                if len(returns) >= 20:
                    valid_markets.append(market_id)
                    returns_by_market[market_id] = np.array(returns)
        
        logger.info(f"found_{len(valid_markets)}_markets_with_sufficient_data")
        
        if len(valid_markets) < 2:
            logger.error("insufficient_valid_markets")
            return
        
        # Compare linear vs non-linear for all pairs
        results = []
        
        for i in range(len(valid_markets)):
            for j in range(i + 1, len(valid_markets)):
                market1_id = valid_markets[i]
                market2_id = valid_markets[j]
                
                returns1 = returns_by_market[market1_id]
                returns2 = returns_by_market[market2_id]
                
                # Compare
                comparison = nonlinear_estimator.compare_linear_vs_nonlinear(
                    returns1, returns2
                )
                
                if comparison:
                    results.append({
                        'market1_id': market1_id,
                        'market2_id': market2_id,
                        **comparison,
                    })
        
        # Analyze results
        total_pairs = len(results)
        nonlinear_pairs = sum(1 for r in results if r['nonlinearity_detected'])
        
        # Sort by nonlinearity strength
        results.sort(key=lambda x: x['nonlinearity_strength'], reverse=True)
        
        summary = {
            'validation_date': datetime.utcnow().isoformat(),
            'lookback_days': lookback_days,
            'markets_analyzed': len(valid_markets),
            'total_pairs': total_pairs,
            'nonlinear_pairs': nonlinear_pairs,
            'nonlinear_percentage': (nonlinear_pairs / total_pairs * 100) if total_pairs > 0 else 0,
            'top_nonlinear_pairs': results[:10],
            'all_results': results,
        }
        
        # Save results
        with open(output_file, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
        
        logger.info(
            "validation_complete",
            output_file=output_file,
            nonlinear_percentage=summary['nonlinear_percentage'],
        )
        
        # Print summary
        print("\n" + "="*80)
        print("NON-LINEAR CORRELATION VALIDATION RESULTS")
        print("="*80)
        print(f"\nMarkets Analyzed: {len(valid_markets)}")
        print(f"Total Pairs: {total_pairs}")
        print(f"Non-Linear Pairs: {nonlinear_pairs} ({summary['nonlinear_percentage']:.1f}%)")
        
        print("\nTop 5 Non-Linear Pairs:")
        print("-" * 80)
        for i, result in enumerate(results[:5], 1):
            print(f"\n{i}. Market Pair:")
            print(f"   Pearson: {result['pearson']:.3f}")
            print(f"   Mutual Info: {result['mutual_info']:.3f}")
            print(f"   Non-linearity: {result['nonlinearity_strength']:.3f}")
            print(f"   Type: {result['correlation_type']}")
        
        print("\n" + "="*80 + "\n")


async def main():
    parser = argparse.ArgumentParser(
        description='Validate non-linear correlation detection'
    )
    parser.add_argument(
        '--lookback-days',
        type=int,
        default=30,
        help='Days of price history to analyze'
    )
    parser.add_argument(
        '--output',
        type=str,
        default='nonlinear_correlation_validation.json',
        help='Output JSON file'
    )
    
    args = parser.parse_args()
    
    await validate_nonlinear_correlation(
        lookback_days=args.lookback_days,
        output_file=args.output,
    )


if __name__ == "__main__":
    asyncio.run(main())
