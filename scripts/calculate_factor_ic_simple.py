#!/usr/bin/env python3
"""
Calculate Information Coefficients (IC) for factors using resolved markets.

This script computes the correlation between factor values and actual outcomes
to measure factor predictive power.
"""

import sys
from pathlib import Path
from decimal import Decimal
from typing import Dict, List, Tuple
import statistics

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel

setup_logging()
logger = get_logger(__name__)


def spearman_rank_correlation(x: List[float], y: List[float]) -> float:
    """
    Calculate Spearman rank correlation coefficient.
    
    Args:
        x: First variable
        y: Second variable
        
    Returns:
        Correlation coefficient (-1 to 1)
    """
    if len(x) != len(y) or len(x) < 3:
        return 0.0
    
    n = len(x)
    
    # Rank the data
    def rank(data):
        sorted_data = sorted(enumerate(data), key=lambda x: x[1])
        ranks = [0] * len(data)
        for rank_val, (original_idx, _) in enumerate(sorted_data, 1):
            ranks[original_idx] = rank_val
        return ranks
    
    ranks_x = rank(x)
    ranks_y = rank(y)
    
    # Calculate correlation
    d_squared = sum((rx - ry) ** 2 for rx, ry in zip(ranks_x, ranks_y))
    
    rho = 1 - (6 * d_squared) / (n * (n**2 - 1))
    
    return rho


def calculate_factor_ics():
    """
    Calculate Information Coefficients for all factors.
    """
    print("=" * 80)
    print("FACTOR INFORMATION COEFFICIENT (IC) CALCULATION")
    print("=" * 80)
    
    db = get_database()
    
    # Get resolved markets
    print("\n1️⃣  Fetching resolved markets...")
    
    with db.session() as session:
        resolved_markets = session.query(MarketModel).filter(
            MarketModel.resolved_outcome_id.isnot(None)
        ).all()
        
        print(f"✅ Found {len(resolved_markets)} resolved markets")
        
        if len(resolved_markets) < 10:
            print("⚠️  Need at least 10 resolved markets for reliable IC calculation")
            print(f"   Current: {len(resolved_markets)} markets")
            return
        
        # Collect factor data and outcomes
        print("\n2️⃣  Extracting factor values and outcomes...")
        
        factor_data: Dict[str, Dict[str, List]] = {
            'liquidity': {'values': [], 'outcomes': []},
            'volume': {'values': [], 'outcomes': []},
            'time_to_close': {'values': [], 'outcomes': []},
            'momentum': {'values': [], 'outcomes': []},
        }
        
        markets_processed = 0
        
        for market in resolved_markets:
            # Get winning outcome
            winning_outcome = session.query(OutcomeModel).filter(
                OutcomeModel.id == market.resolved_outcome_id
            ).first()
            
            if not winning_outcome:
                continue
            
            # Get all outcomes for this market
            all_outcomes = session.query(OutcomeModel).filter(
                OutcomeModel.market_id == market.id
            ).all()
            
            if len(all_outcomes) != 2:  # Only binary markets for now
                continue
            
            # Determine if this was a "Yes" or "No" win (1 or 0)
            outcome_value = 1.0 if winning_outcome.name and 'yes' in winning_outcome.name.lower() else 0.0
            
            # Extract factor values
            # Liquidity
            if market.liquidity and float(market.liquidity) > 0:
                factor_data['liquidity']['values'].append(float(market.liquidity))
                factor_data['liquidity']['outcomes'].append(outcome_value)
            
            # Volume
            if market.volume_total and float(market.volume_total) > 0:
                factor_data['volume']['values'].append(float(market.volume_total))
                factor_data['volume']['outcomes'].append(outcome_value)
            
            # Time to close (days)
            if market.end_date and market.created_at:
                days_to_close = (market.end_date - market.created_at).total_seconds() / 86400
                if days_to_close > 0:
                    factor_data['time_to_close']['values'].append(days_to_close)
                    factor_data['time_to_close']['outcomes'].append(outcome_value)
            
            # Momentum (current price - this is a proxy)
            initial_outcome = all_outcomes[0]
            if initial_outcome.price and float(initial_outcome.price) > 0:
                factor_data['momentum']['values'].append(float(initial_outcome.price))
                factor_data['momentum']['outcomes'].append(outcome_value)
            
            markets_processed += 1
        
        print(f"✅ Processed {markets_processed} markets")
        
        # Calculate ICs
        print("\n3️⃣  Calculating Information Coefficients...")
        print("-" * 80)
        
        ics = {}
        
        for factor_name, data in factor_data.items():
            if len(data['values']) >= 10:
                ic = spearman_rank_correlation(data['values'], data['outcomes'])
                ics[factor_name] = {
                    'ic': ic,
                    'n_markets': len(data['values']),
                    'mean_value': statistics.mean(data['values']),
                    'stdev_value': statistics.stdev(data['values']) if len(data['values']) > 1 else 0.0
                }
            else:
                ics[factor_name] = {
                    'ic': 0.0,
                    'n_markets': len(data['values']),
                    'mean_value': 0.0,
                    'stdev_value': 0.0
                }
        
        # Display results
        print(f"\n{'Factor':<20} {'IC':<10} {'N':<8} {'Mean':<15} {'StDev':<15} {'Signal':<10}")
        print("-" * 80)
        
        # Sort by absolute IC value
        sorted_factors = sorted(ics.items(), key=lambda x: abs(x[1]['ic']), reverse=True)
        
        for factor_name, metrics in sorted_factors:
            ic_val = metrics['ic']
            n = metrics['n_markets']
            mean_val = metrics['mean_value']
            stdev_val = metrics['stdev_value']
            
            # Interpret IC
            if abs(ic_val) > 0.05:
                signal = "✅ Strong"
            elif abs(ic_val) > 0.02:
                signal = "⚠️  Weak"
            else:
                signal = "❌ None"
            
            print(f"{factor_name:<20} {ic_val:>7.4f}   {n:<8} {mean_val:>13.2f}  {stdev_val:>13.2f}  {signal:<10}")
        
        # Summary
        print("\n" + "=" * 80)
        print("INTERPRETATION")
        print("=" * 80)
        print("IC > 0.05:  Strong predictive power")
        print("IC > 0.02:  Weak predictive power")
        print("IC < 0.02:  No significant predictive power")
        print()
        print("Positive IC: Higher factor value → Higher probability of 'Yes' outcome")
        print("Negative IC: Higher factor value → Higher probability of 'No' outcome")
        print("=" * 80)
        
        # Recommendations
        print("\n📊 RECOMMENDATIONS")
        print("-" * 80)
        
        strong_factors = [f for f, m in ics.items() if abs(m['ic']) > 0.05]
        weak_factors = [f for f, m in ics.items() if 0.02 < abs(m['ic']) <= 0.05]
        
        if strong_factors:
            print(f"✅ Strong Factors ({len(strong_factors)}): {', '.join(strong_factors)}")
            print("   → Use these factors with higher weights in models")
        
        if weak_factors:
            print(f"⚠️  Weak Factors ({len(weak_factors)}): {', '.join(weak_factors)}")
            print("   → Consider combining with other signals")
        
        no_signal_factors = [f for f, m in ics.items() if abs(m['ic']) <= 0.02]
        if no_signal_factors:
            print(f"❌ No Signal ({len(no_signal_factors)}): {', '.join(no_signal_factors)}")
            print("   → Re-evaluate or remove from models")
        
        print()
        print(f"Based on {markets_processed} resolved markets from 2020-2021")
        print("=" * 80)


if __name__ == "__main__":
    try:
        calculate_factor_ics()
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
