"""
Calibrate correlation defaults from historical price data.

Analyzes actual observed correlations and recommends adjustments to:
- Category-based correlation defaults
- Keyword correlation overrides
- Correlation thresholds
"""

import asyncio
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from typing import Dict, Tuple
import argparse
import json

import numpy as np
import pandas as pd

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market
from polytrader.data.storage import get_database, MarketRepository, OHLCVBarRepository
from polytrader.risk.polymarket.kelly.config import KellyConfig
from polytrader.risk.polymarket.kelly.correlation_estimator import CorrelationEstimator
from polytrader.risk.polymarket.kelly.category_defaults import CategoryCorrelationDefaults

logger = get_logger(__name__)


class CorrelationCalibrator:
    """Calibrate correlation defaults from historical data."""
    
    def __init__(self, lookback_days: int = 90):
        self.lookback_days = lookback_days
        self.database = get_database()
        self.config = KellyConfig()
        self.estimator = CorrelationEstimator(self.config, database=self.database)
        self.defaults = CategoryCorrelationDefaults()
        
        # Storage for analysis
        self.observed_correlations: Dict[Tuple[str, str], list[float]] = defaultdict(list)
        self.category_correlations: Dict[Tuple[str, str], list[float]] = defaultdict(list)
        self.keyword_correlations: Dict[Tuple[str, str], list[float]] = defaultdict(list)
    
    async def run_calibration(self) -> dict:
        """Run full calibration analysis."""
        
        logger.info(
            "starting_correlation_calibration",
            lookback_days=self.lookback_days,
        )
        
        # Get markets with sufficient history
        markets = await self._get_markets_with_history()
        logger.info(f"found_{len(markets)}_markets_with_history")
        
        if len(markets) < 2:
            logger.error("insufficient_markets_for_calibration")
            return {'error': 'Need at least 2 markets with price history'}
        
        # Compute all pairwise correlations
        await self._compute_pairwise_correlations(markets)
        
        # Analyze by category
        category_analysis = self._analyze_category_correlations(markets)
        
        # Analyze by keywords
        keyword_analysis = self._analyze_keyword_correlations(markets)
        
        # Generate recommendations
        recommendations = self._generate_recommendations(
            category_analysis, keyword_analysis
        )
        
        report = {
            'calibration_date': datetime.now(timezone.utc).isoformat(),
            'lookback_days': self.lookback_days,
            'num_markets': len(markets),
            'num_correlations_computed': sum(len(v) for v in self.observed_correlations.values()),
            'category_analysis': category_analysis,
            'keyword_analysis': keyword_analysis,
            'recommendations': recommendations,
        }
        
        logger.info("correlation_calibration_complete")
        
        return report
    
    async def _get_markets_with_history(self) -> list[Market]:
        """Get markets that have sufficient price history."""
        
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        
        with self.database.session() as session:
            repo = MarketRepository(session)
            
            # Get all markets
            markets_models = repo.get_all()
            
            markets_with_history = []
            
            for m in markets_models:
                # Check if market has sufficient OHLCV data
                ohlcv_repo = OHLCVBarRepository(session)
                bars = ohlcv_repo.get_recent(
                    market_id=m.id,
                    since=cutoff_date,
                    limit=1,
                )
                
                if bars:
                    try:
                        from polytrader.core.models_polymarket import MarketStatus, MarketType
                        
                        market = Market(
                            id=m.id,
                            slug=m.slug,
                            question=m.question,
                            description=m.description,
                            category=m.category,
                            status=MarketStatus(m.status) if m.status else MarketStatus.OPEN,
                            market_type=MarketType(m.market_type) if m.market_type else MarketType.BINARY,
                            start_date=m.start_date,
                            end_date=m.end_date,
                            volume_total=m.volume_total,
                            volume_24h=m.volume_24h,
                            liquidity=m.liquidity,
                        )
                        markets_with_history.append(market)
                    except Exception as e:
                        logger.warning(f"market_conversion_failed", market_id=m.id, error=str(e))
            
            return markets_with_history
    
    async def _compute_pairwise_correlations(self, markets: list[Market]):
        """Compute correlations between all market pairs."""
        
        logger.info(f"computing_correlations_for_{len(markets)}_markets")
        
        n = len(markets)
        computed = 0
        
        for i in range(n):
            for j in range(i + 1, n):
                market1 = markets[i]
                market2 = markets[j]
                
                # Compute price-based correlation
                corr = self.estimator.compute_price_correlation(
                    market1.id, market2.id, market1, market2
                )
                
                if corr is not None:
                    # Store observed correlation
                    pair_key = tuple(sorted([market1.id, market2.id]))
                    self.observed_correlations[pair_key].append(corr)
                    
                    # Group by category
                    if market1.category and market2.category:
                        cat_key = tuple(sorted([market1.category, market2.category]))
                        self.category_correlations[cat_key].append(corr)
                    
                    # Group by keywords
                    keywords1 = self.defaults._extract_keywords(market1.question)
                    keywords2 = self.defaults._extract_keywords(market2.question)
                    
                    for kw1 in keywords1:
                        for kw2 in keywords2:
                            kw_key = tuple(sorted([kw1, kw2]))
                            self.keyword_correlations[kw_key].append(corr)
                    
                    computed += 1
                    
                    if computed % 100 == 0:
                        logger.info(f"computed_{computed}_correlations")
        
        logger.info(f"correlation_computation_complete", total_computed=computed)
    
    def _analyze_category_correlations(self, markets: list[Market]) -> dict:
        """Analyze observed correlations by category."""
        
        analysis = {}
        
        for cat_pair, correlations in self.category_correlations.items():
            if not correlations:
                continue
            
            observed_median = float(np.median(correlations))
            observed_mean = float(np.mean(correlations))
            observed_std = float(np.std(correlations))
            
            # Get current default
            current_default = self.defaults.CATEGORY_DEFAULTS.get(cat_pair, 0.2)
            
            # Calculate difference
            difference = observed_median - current_default
            
            analysis[f"{cat_pair[0]}_{cat_pair[1]}"] = {
                'category_pair': cat_pair,
                'num_observations': len(correlations),
                'observed_median': observed_median,
                'observed_mean': observed_mean,
                'observed_std': observed_std,
                'current_default': current_default,
                'difference': difference,
                'recommendation': self._get_recommendation(difference, observed_std),
            }
        
        # Sort by absolute difference (biggest mismatches first)
        analysis = dict(sorted(
            analysis.items(),
            key=lambda x: abs(x[1]['difference']),
            reverse=True
        ))
        
        return analysis
    
    def _analyze_keyword_correlations(self, markets: list[Market]) -> dict:
        """Analyze observed correlations by keywords."""
        
        analysis = {}
        
        for kw_pair, correlations in self.keyword_correlations.items():
            if not correlations or len(correlations) < 3:  # Need at least 3 observations
                continue
            
            observed_median = float(np.median(correlations))
            observed_mean = float(np.mean(correlations))
            observed_std = float(np.std(correlations))
            
            # Get current override (if exists)
            current_override = self.defaults.KEYWORD_OVERRIDES.get(kw_pair, None)
            
            # Calculate difference
            if current_override is not None:
                difference = observed_median - current_override
            else:
                difference = None  # New keyword pair
            
            analysis[f"{kw_pair[0]}_{kw_pair[1]}"] = {
                'keyword_pair': kw_pair,
                'num_observations': len(correlations),
                'observed_median': observed_median,
                'observed_mean': observed_mean,
                'observed_std': observed_std,
                'current_override': current_override,
                'difference': difference,
                'recommendation': (
                    self._get_recommendation(difference, observed_std)
                    if difference is not None
                    else 'NEW: Consider adding this keyword pair'
                ),
            }
        
        # Sort by number of observations (most common pairs first)
        analysis = dict(sorted(
            analysis.items(),
            key=lambda x: x[1]['num_observations'],
            reverse=True
        ))
        
        return analysis
    
    def _get_recommendation(self, difference: float, std: float) -> str:
        """Get recommendation based on observed vs configured."""
        
        if abs(difference) < 0.05:
            return "✅ GOOD: Current setting is accurate"
        elif abs(difference) < 0.1:
            return "⚠️ MINOR: Small adjustment recommended"
        elif difference > 0:
            return f"🔴 INCREASE: Observed correlation {abs(difference):.2f} higher than configured"
        else:
            return f"🔵 DECREASE: Observed correlation {abs(difference):.2f} lower than configured"
    
    def _generate_recommendations(
        self, category_analysis: dict, keyword_analysis: dict
    ) -> dict:
        """Generate actionable recommendations."""
        
        recommendations = {
            'category_updates': [],
            'keyword_updates': [],
            'new_keywords': [],
            'threshold_tuning': {},
        }
        
        # Category recommendations (top 5 biggest mismatches)
        for key, data in list(category_analysis.items())[:5]:
            if abs(data['difference']) >= 0.1:  # Significant difference
                recommendations['category_updates'].append({
                    'category_pair': data['category_pair'],
                    'current': data['current_default'],
                    'recommended': round(data['observed_median'], 2),
                    'reason': f"Observed {data['num_observations']} correlations, "
                             f"median {data['observed_median']:.2f} vs default {data['current_default']:.2f}"
                })
        
        # Keyword recommendations (top 10 most frequent)
        for key, data in list(keyword_analysis.items())[:10]:
            if data['current_override'] is not None and abs(data['difference']) >= 0.1:
                recommendations['keyword_updates'].append({
                    'keyword_pair': data['keyword_pair'],
                    'current': data['current_override'],
                    'recommended': round(data['observed_median'], 2),
                    'observations': data['num_observations'],
                })
            elif data['current_override'] is None and data['num_observations'] >= 5:
                recommendations['new_keywords'].append({
                    'keyword_pair': data['keyword_pair'],
                    'recommended': round(data['observed_median'], 2),
                    'observations': data['num_observations'],
                    'confidence': 'HIGH' if data['num_observations'] >= 10 else 'MEDIUM',
                })
        
        # Threshold tuning
        all_correlations = [
            corr for corrs in self.observed_correlations.values()
            for corr in corrs
        ]
        
        if all_correlations:
            recommendations['threshold_tuning'] = {
                'current_high_threshold': 0.7,
                'p95_correlation': float(np.percentile(all_correlations, 95)),
                'p90_correlation': float(np.percentile(all_correlations, 90)),
                'p75_correlation': float(np.percentile(all_correlations, 75)),
                'recommendation': (
                    f"Consider threshold of {float(np.percentile(all_correlations, 90)):.2f} "
                    f"to capture top 10% of correlations"
                ),
            }
        
        return recommendations


async def main():
    """Run correlation calibration."""
    
    parser = argparse.ArgumentParser(
        description='Calibrate correlation defaults from historical data'
    )
    parser.add_argument(
        '--lookback-days',
        type=int,
        default=90,
        help='Number of days of history to analyze'
    )
    parser.add_argument(
        '--output',
        type=str,
        default='correlation_calibration.json',
        help='Output file for calibration results'
    )
    
    args = parser.parse_args()
    
    # Run calibration
    calibrator = CorrelationCalibrator(lookback_days=args.lookback_days)
    report = await calibrator.run_calibration()
    
    # Save results
    with open(args.output, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    logger.info(f"Calibration results saved to {args.output}")
    
    # Print summary
    print("\n" + "="*80)
    print("CORRELATION CALIBRATION REPORT")
    print("="*80)
    
    print(f"\nAnalysis Period: {args.lookback_days} days")
    print(f"Markets Analyzed: {report['num_markets']}")
    print(f"Correlations Computed: {report['num_correlations_computed']}")
    
    print("\n📊 TOP CATEGORY MISMATCHES:")
    print("-" * 80)
    for update in report['recommendations']['category_updates'][:5]:
        cat1, cat2 = update['category_pair']
        print(f"\n{cat1} × {cat2}:")
        print(f"  Current:     {update['current']:.2f}")
        print(f"  Recommended: {update['recommended']:.2f}")
        print(f"  Reason: {update['reason']}")
    
    print("\n🔑 TOP KEYWORD UPDATES:")
    print("-" * 80)
    for update in report['recommendations']['keyword_updates'][:5]:
        kw1, kw2 = update['keyword_pair']
        print(f"\n'{kw1}' × '{kw2}':")
        print(f"  Current:     {update['current']:.2f}")
        print(f"  Recommended: {update['recommended']:.2f}")
        print(f"  Observations: {update['observations']}")
    
    print("\n✨ NEW KEYWORDS TO ADD:")
    print("-" * 80)
    for new_kw in report['recommendations']['new_keywords'][:5]:
        kw1, kw2 = new_kw['keyword_pair']
        print(f"\n'{kw1}' × '{kw2}': {new_kw['recommended']:.2f}")
        print(f"  Confidence: {new_kw['confidence']} ({new_kw['observations']} observations)")
    
    print("\n🎯 THRESHOLD TUNING:")
    print("-" * 80)
    tuning = report['recommendations']['threshold_tuning']
    print(f"Current high correlation threshold: {tuning['current_high_threshold']:.2f}")
    print(f"95th percentile: {tuning['p95_correlation']:.2f}")
    print(f"90th percentile: {tuning['p90_correlation']:.2f}")
    print(f"75th percentile: {tuning['p75_correlation']:.2f}")
    print(f"\n{tuning['recommendation']}")
    
    print("\n" + "="*80 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
