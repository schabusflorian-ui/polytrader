"""
Backtest systemic risk detection and contagion prevention.

Tests whether systemic risk analysis would have prevented portfolio blow-ups
from correlated market movements.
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
from polytrader.risk.polymarket.kelly.systemic_risk_analyzer import SystemicRiskAnalyzer
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.config import KellyConfig

logger = get_logger(__name__)


async def backtest_systemic_risk(
    start_date: str,
    end_date: str,
    output_file: str = "systemic_risk_backtest.json",
):
    """
    Backtest systemic risk detection.
    
    Args:
        start_date: Start date (YYYY-MM-DD).
        end_date: End date (YYYY-MM-DD).
        output_file: Output JSON file.
    """
    logger.info(
        "starting_systemic_risk_backtest",
        start_date=start_date,
        end_date=end_date,
    )
    
    database = get_database()
    config = KellyConfig()
    
    # Initialize analyzers
    systemic_analyzer = SystemicRiskAnalyzer(
        correlation_threshold=0.5,
        importance_threshold=0.15,
        contagion_threshold=0.5,
    )
    
    correlation_estimator = CorrelationEstimator(config, database=database)
    
    # Get markets
    with database.session() as session:
        market_repo = MarketRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        # Get markets active during period
        start_dt = datetime.fromisoformat(start_date)
        end_dt = datetime.fromisoformat(end_date)
        
        markets_models = market_repo.get_all()
        market_ids = [m.id for m in markets_models[:50]]  # Limit for performance
        
        # Get price history
        prices_by_market = ohlcv_repo.get_recent_prices_for_markets(
            market_ids=market_ids,
            hours=(end_dt - start_dt).days * 24,
            timeframe="1h",
        )
        
        # Calculate returns
        returns_by_market = {}
        for market_id, prices in prices_by_market.items():
            if len(prices) >= 20:
                returns = []
                for i in range(1, len(prices)):
                    p_prev = float(prices[i-1][1])
                    p_curr = float(prices[i][1])
                    if p_prev > 0 and p_curr > 0:
                        ret = np.log(p_curr / p_prev)
                        returns.append(ret)
                
                if len(returns) >= 20:
                    returns_by_market[market_id] = np.array(returns)
        
        valid_markets = list(returns_by_market.keys())
        logger.info(f"analyzing_{len(valid_markets)}_markets")
        
        if len(valid_markets) < 5:
            logger.error("insufficient_markets_for_analysis")
            return
        
        # Calculate correlation matrix
        n = len(valid_markets)
        corr_matrix = np.eye(n)
        
        for i in range(n):
            for j in range(i + 1, n):
                returns1 = returns_by_market[valid_markets[i]]
                returns2 = returns_by_market[valid_markets[j]]
                
                min_len = min(len(returns1), len(returns2))
                returns1_aligned = returns1[-min_len:]
                returns2_aligned = returns2[-min_len:]
                
                if np.std(returns1_aligned) > 0 and np.std(returns2_aligned) > 0:
                    corr = float(np.corrcoef(returns1_aligned, returns2_aligned)[0, 1])
                    if not np.isnan(corr):
                        corr_matrix[i, j] = corr
                        corr_matrix[j, i] = corr
        
        # Build network
        network = systemic_analyzer.build_correlation_network(
            markets=valid_markets,
            correlation_matrix=corr_matrix,
        )
        
        # Calculate systemic importance
        importance_scores = systemic_analyzer.calculate_systemic_importance(network)
        
        # Identify critical markets
        critical_markets = systemic_analyzer.identify_critical_markets(network, top_n=10)
        
        # Identify vulnerability clusters
        clusters = systemic_analyzer.identify_vulnerability_clusters(network)
        
        # Calculate network fragility
        fragility = systemic_analyzer.calculate_network_fragility(network)
        
        # Test contagion for top markets
        contagion_tests = []
        for market_id in list(importance_scores.keys())[:5]:
            contagion = systemic_analyzer.detect_contagion_risk(
                G=network,
                source_market=market_id,
            )
            contagion_tests.append({
                'market_id': market_id,
                'importance': importance_scores[market_id],
                **contagion,
            })
        
        # Simulate cascade from most important market
        if critical_markets:
            most_critical = critical_markets[0]['market_id']
            cascade = systemic_analyzer.simulate_contagion_cascade(
                G=network,
                failed_markets=[most_critical],
                contagion_probability=0.7,
            )
        else:
            cascade = None
        
        # Compile results
        results = {
            'backtest_period': {
                'start_date': start_date,
                'end_date': end_date,
            },
            'markets_analyzed': len(valid_markets),
            'network_stats': {
                'num_nodes': len(network.nodes()),
                'num_edges': len(network.edges()),
                'density': float(fragility['density']),
            },
            'fragility': fragility,
            'critical_markets': critical_markets,
            'vulnerability_clusters': clusters,
            'contagion_tests': contagion_tests,
            'cascade_simulation': cascade,
        }
        
        # Save results
        with open(output_file, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        
        logger.info(
            "backtest_complete",
            output_file=output_file,
        )
        
        # Print summary
        print("\n" + "="*80)
        print("SYSTEMIC RISK BACKTEST RESULTS")
        print("="*80)
        
        print(f"\nPeriod: {start_date} to {end_date}")
        print(f"Markets Analyzed: {len(valid_markets)}")
        print(f"Network Density: {fragility['density']:.2%}")
        print(f"Fragility Score: {fragility['fragility_score']:.2%}")
        
        print("\nTop 5 Critical Markets:")
        print("-" * 80)
        for i, market in enumerate(critical_markets[:5], 1):
            print(f"{i}. Market: {market['market_id']}")
            print(f"   Critical Score: {market['critical_score']:.3f}")
            print(f"   PageRank: {market['pagerank']:.3f}")
            print(f"   Betweenness: {market['betweenness']:.3f}")
        
        print("\nVulnerability Clusters:")
        print("-" * 80)
        for i, cluster in enumerate(clusters[:3], 1):
            print(f"\nCluster {i}:")
            print(f"   Size: {cluster['size']} markets")
            print(f"   Density: {cluster['density']:.2%}")
            print(f"   Avg Correlation: {cluster['avg_correlation']:.2f}")
        
        if cascade:
            print("\nContagion Cascade Simulation:")
            print("-" * 80)
            print(f"Initial Failures: {len(cascade['failed_markets_initial'])}")
            print(f"Final Failures: {len(cascade['failed_markets_final'])}")
            print(f"Cascade Size: {cascade['cascade_size']:.1%} of portfolio")
            print(f"Iterations: {cascade['cascade_iterations']}")
        
        print("\n" + "="*80 + "\n")


async def main():
    parser = argparse.ArgumentParser(
        description='Backtest systemic risk detection'
    )
    parser.add_argument(
        '--start-date',
        type=str,
        default='2023-01-01',
        help='Start date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--end-date',
        type=str,
        default='2024-01-01',
        help='End date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--output',
        type=str,
        default='systemic_risk_backtest.json',
        help='Output JSON file'
    )
    
    args = parser.parse_args()
    
    await backtest_systemic_risk(
        start_date=args.start_date,
        end_date=args.end_date,
        output_file=args.output,
    )


if __name__ == "__main__":
    asyncio.run(main())
