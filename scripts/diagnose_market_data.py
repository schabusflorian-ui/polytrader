#!/usr/bin/env python3
"""
Diagnostic script to understand market and outcome data structure.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.data.storage.database import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository


def diagnose_data():
    """Diagnose market and outcome data structure."""
    print("="*70)
    print("Market Data Structure Diagnostic")
    print("="*70)
    
    database = get_database()
    
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        
        # Get a sample of markets
        print("\n📊 Loading sample markets...")
        markets = market_repo.list_open(limit=20)
        print(f"   Found {len(markets)} markets\n")
        
        # Analyze outcome structure
        outcomes_per_market = {}
        
        for market in markets[:10]:
            outcomes = outcome_repo.get_by_market(market.id)
            outcomes_per_market[market.id] = outcomes
            
            print(f"Market: {market.question[:60]}...")
            print(f"  ID: {market.id}")
            print(f"  Type: {market.market_type}")
            print(f"  Status: {market.status}")
            print(f"  Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
            print(f"  Outcomes: {len(outcomes)}")
            
            for i, outcome in enumerate(outcomes, 1):
                print(f"    {i}. {outcome.name}")
                print(f"       Price: {float(outcome.price):.4f}")
                print(f"       ID: {outcome.id}")
            
            # Calculate probability sum
            if outcomes:
                total_prob = sum(float(o.price) for o in outcomes)
                deviation = abs(total_prob - 1.0)
                print(f"  Total Probability: {total_prob:.4f}")
                print(f"  Deviation from 1.0: {deviation:.4f}")
                
                if deviation > 0.01:
                    print(f"  ⚠️  ARBITRAGE OPPORTUNITY! (deviation > 1%)")
            print()
        
        # Summary
        print("="*70)
        print("SUMMARY")
        print("="*70)
        
        outcome_counts = {}
        for outcomes in outcomes_per_market.values():
            count = len(outcomes)
            outcome_counts[count] = outcome_counts.get(count, 0) + 1
        
        print(f"\nOutcome Count Distribution:")
        for count, freq in sorted(outcome_counts.items()):
            print(f"  {count} outcome(s): {freq} markets")
        
        # Check for arbitrage opportunities
        arb_opportunities = 0
        for outcomes in outcomes_per_market.values():
            if len(outcomes) >= 2:
                total_prob = sum(float(o.price) for o in outcomes)
                deviation = abs(total_prob - 1.0)
                if deviation > 0.01:
                    arb_opportunities += 1
        
        print(f"\nArbitrage Opportunities (>1% deviation): {arb_opportunities}/{len(outcomes_per_market)}")
        
        if outcome_counts.get(1, 0) > 0:
            print(f"\n⚠️  {outcome_counts[1]} markets have only 1 outcome")
            print(f"   This suggests binary markets may store only YES, with NO implied")
            print(f"   Statistical arbitrage strategy expects 2+ explicit outcomes")


if __name__ == "__main__":
    diagnose_data()
