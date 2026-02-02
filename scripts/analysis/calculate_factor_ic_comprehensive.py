#!/usr/bin/env python3
"""
Comprehensive Factor IC Analysis with category and temporal breakdown.

Calculates Information Coefficients across:
- All markets (global)
- By category (politics, crypto, sports, etc.)
- By time period (2020, 2021, 2022, 2023, 2024)
- Cross-validation (train on old, test on new)
"""

import sys
from pathlib import Path
from decimal import Decimal
from typing import Dict, List, Tuple
import statistics
from datetime import datetime

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel

setup_logging()
logger = get_logger(__name__)


def spearman_rank_correlation(x: List[float], y: List[float]) -> float:
    """Calculate Spearman rank correlation coefficient."""
    if len(x) != len(y) or len(x) < 3:
        return 0.0
    
    n = len(x)
    
    def rank(data):
        sorted_data = sorted(enumerate(data), key=lambda x: x[1])
        ranks = [0] * len(data)
        for rank_val, (original_idx, _) in enumerate(sorted_data, 1):
            ranks[original_idx] = rank_val
        return ranks
    
    ranks_x = rank(x)
    ranks_y = rank(y)
    
    d_squared = sum((rx - ry) ** 2 for rx, ry in zip(ranks_x, ranks_y))
    
    rho = 1 - (6 * d_squared) / (n * (n**2 - 1))
    
    return rho


def calculate_ics_for_segment(markets: List[MarketModel], session) -> Dict[str, Dict]:
    """Calculate ICs for a segment of markets."""
    outcome_repo = session.query(OutcomeModel)
    
    factor_data = {
        'liquidity': {'values': [], 'outcomes': []},
        'volume': {'values': [], 'outcomes': []},
        'momentum': {'values': [], 'outcomes': []},
    }
    
    for market in markets:
        winning_outcome = session.query(OutcomeModel).filter(
            OutcomeModel.id == market.resolved_outcome_id
        ).first()
        
        if not winning_outcome:
            continue
        
        all_outcomes = session.query(OutcomeModel).filter(
            OutcomeModel.market_id == market.id
        ).all()
        
        if len(all_outcomes) != 2:
            continue
        
        outcome_value = 1.0 if winning_outcome.name and 'yes' in winning_outcome.name.lower() else 0.0
        
        # Liquidity
        if market.liquidity and float(market.liquidity) > 0:
            factor_data['liquidity']['values'].append(float(market.liquidity))
            factor_data['liquidity']['outcomes'].append(outcome_value)
        
        # Volume
        if market.volume_total and float(market.volume_total) > 0:
            factor_data['volume']['values'].append(float(market.volume_total))
            factor_data['volume']['outcomes'].append(outcome_value)
        
        # Momentum
        initial_outcome = all_outcomes[0]
        if initial_outcome.price and float(initial_outcome.price) > 0:
            factor_data['momentum']['values'].append(float(initial_outcome.price))
            factor_data['momentum']['outcomes'].append(outcome_value)
    
    # Calculate ICs
    ics = {}
    for factor_name, data in factor_data.items():
        if len(data['values']) >= 10:
            ic = spearman_rank_correlation(data['values'], data['outcomes'])
            ics[factor_name] = {
                'ic': ic,
                'n': len(data['values']),
                'mean': statistics.mean(data['values']),
                'std': statistics.stdev(data['values']) if len(data['values']) > 1 else 0.0
            }
        else:
            ics[factor_name] = {'ic': 0.0, 'n': len(data['values']), 'mean': 0.0, 'std': 0.0}
    
    return ics


def comprehensive_ic_analysis():
    """Run comprehensive IC analysis."""
    print("=" * 80)
    print("COMPREHENSIVE FACTOR IC ANALYSIS")
    print("=" * 80)
    
    db = get_database()
    
    with db.session() as session:
        # Get all resolved markets
        resolved_markets = session.query(MarketModel).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).all()
        
        print(f"\n📊 Total Resolved Markets: {len(resolved_markets)}")
        
        if len(resolved_markets) < 50:
            print(f"\n⚠️  Warning: Only {len(resolved_markets)} resolved markets")
            print("   Recommendation: Need at least 50 for reliable analysis")
            print("   Run resolution backfill first")
            return
        
        # 1. GLOBAL ICs
        print("\n" + "=" * 80)
        print("1️⃣  GLOBAL FACTOR ICs (All Markets)")
        print("=" * 80)
        
        global_ics = calculate_ics_for_segment(resolved_markets, session)
        
        print(f"\n{'Factor':<15} {'IC':>8} {'N':>6} {'Mean':>12} {'StDev':>12} {'Signal':<15}")
        print("-" * 80)
        
        for factor, metrics in sorted(global_ics.items(), key=lambda x: abs(x[1]['ic']), reverse=True):
            ic = metrics['ic']
            n = metrics['n']
            mean = metrics['mean']
            std = metrics['std']
            
            if abs(ic) > 0.05:
                signal = "✅ Strong"
            elif abs(ic) > 0.02:
                signal = "⚠️  Weak"
            else:
                signal = "❌ None"
            
            print(f"{factor:<15} {ic:>8.4f} {n:>6} {mean:>12.2f} {std:>12.2f} {signal:<15}")
        
        # 2. CATEGORY-SPECIFIC ICs
        print("\n" + "=" * 80)
        print("2️⃣  CATEGORY-SPECIFIC FACTOR ICs")
        print("=" * 80)
        
        categories = {}
        for market in resolved_markets:
            if market.category:
                if market.category not in categories:
                    categories[market.category] = []
                categories[market.category].append(market)
        
        # Only show categories with 20+ markets
        major_categories = {cat: markets for cat, markets in categories.items() if len(markets) >= 20}
        
        print(f"\nAnalyzing {len(major_categories)} categories with 20+ resolved markets:\n")
        
        category_ic_summary = {}
        
        for category, markets in sorted(major_categories.items(), key=lambda x: len(x[1]), reverse=True):
            print(f"\n📂 {category} ({len(markets)} markets)")
            print("-" * 60)
            
            cat_ics = calculate_ics_for_segment(markets, session)
            category_ic_summary[category] = cat_ics
            
            for factor, metrics in sorted(cat_ics.items(), key=lambda x: abs(x[1]['ic']), reverse=True):
                ic = metrics['ic']
                n = metrics['n']
                
                if n >= 10:
                    print(f"  {factor:<12} IC={ic:>7.4f}  (N={n:>3})")
        
        # 3. TEMPORAL ICs
        print("\n" + "=" * 80)
        print("3️⃣  TEMPORAL FACTOR ICs (By Year)")
        print("=" * 80)
        
        years = {}
        for market in resolved_markets:
            if market.resolution_date:
                year = market.resolution_date.year
                if year not in years:
                    years[year] = []
                years[year].append(market)
        
        print(f"\nAnalyzing {len(years)} years:\n")
        
        temporal_ic_summary = {}
        
        for year in sorted(years.keys()):
            markets = years[year]
            if len(markets) < 10:
                continue
            
            print(f"\n📅 {year} ({len(markets)} markets)")
            print("-" * 60)
            
            year_ics = calculate_ics_for_segment(markets, session)
            temporal_ic_summary[year] = year_ics
            
            for factor, metrics in sorted(year_ics.items(), key=lambda x: abs(x[1]['ic']), reverse=True):
                ic = metrics['ic']
                n = metrics['n']
                
                if n >= 10:
                    print(f"  {factor:<12} IC={ic:>7.4f}  (N={n:>3})")
        
        # 4. SUMMARY & RECOMMENDATIONS
        print("\n" + "=" * 80)
        print("4️⃣  SUMMARY & RECOMMENDATIONS")
        print("=" * 80)
        
        # Best factors overall
        print("\n🥇 Strongest Global Factors:")
        strong_factors = [(f, m['ic']) for f, m in global_ics.items() if abs(m['ic']) > 0.05 and m['n'] >= 20]
        if strong_factors:
            for factor, ic in sorted(strong_factors, key=lambda x: abs(x[1]), reverse=True):
                print(f"  • {factor}: IC = {ic:.4f}")
        else:
            print("  None found (all ICs < 0.05)")
        
        # Category insights
        print("\n📊 Category-Specific Insights:")
        for category, cat_ics in list(category_ic_summary.items())[:5]:
            best_factor = max(cat_ics.items(), key=lambda x: abs(x[1]['ic']))
            if abs(best_factor[1]['ic']) > 0.05:
                print(f"  • {category}: {best_factor[0]} works best (IC={best_factor[1]['ic']:.4f})")
        
        # Temporal stability
        print("\n⏰ Temporal Stability:")
        if len(temporal_ic_summary) >= 2:
            momentum_ics_by_year = {year: ics.get('momentum', {}).get('ic', 0) 
                                   for year, ics in temporal_ic_summary.items()}
            if momentum_ics_by_year:
                ic_variance = statistics.variance(list(momentum_ics_by_year.values())) if len(momentum_ics_by_year) > 1 else 0
                print(f"  Momentum IC variance across years: {ic_variance:.4f}")
                if ic_variance < 0.01:
                    print("  ✅ Factors are STABLE over time")
                else:
                    print("  ⚠️  Factors show temporal DRIFT - consider regime-specific models")
        
        # Final recommendation
        print("\n" + "=" * 80)
        print("🎯 PRODUCTION RECOMMENDATIONS")
        print("=" * 80)
        
        print("\nRecommended Factor Weights (Global):")
        total_abs_ic = sum(abs(m['ic']) for m in global_ics.values() if m['n'] >= 20)
        if total_abs_ic > 0:
            for factor, metrics in sorted(global_ics.items(), key=lambda x: abs(x[1]['ic']), reverse=True):
                if metrics['n'] >= 20:
                    weight = abs(metrics['ic']) / total_abs_ic
                    print(f"  {factor:<15} {weight:>6.1%}  (IC={metrics['ic']:>7.4f})")
        
        if len(major_categories) > 0:
            print("\n💡 Consider category-specific weights for:")
            for category in list(major_categories.keys())[:3]:
                print(f"  • {category}")
        
        print("\n" + "=" * 80)
        print(f"Analysis complete on {len(resolved_markets)} resolved markets")
        print("=" * 80)


if __name__ == "__main__":
    try:
        comprehensive_ic_analysis()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
