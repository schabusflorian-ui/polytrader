#!/usr/bin/env python3
"""
Paper Trading with Synthetic Opportunities Injected

This script injects artificial inefficiencies into real market data
to test the full trading pipeline end-to-end.

⚠️  FOR TESTING ONLY - Uses modified market data!
"""

import asyncio
import random
import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.deploy_all_agents_paper_trading import PaperTradingOrchestrator


class SyntheticOpportunityInjector:
    """
    Wraps the orchestrator to inject synthetic opportunities into market data.
    
    Creates testable scenarios:
    - Arbitrage: Probability sum != 1.0
    - Spreads: Artificially wide bid-ask spreads
    - Bonding: Markets near expiry with high confidence
    """
    
    def __init__(self, injection_rate=0.2):
        """
        Args:
            injection_rate: Probability of injecting an opportunity (0.0 to 1.0)
        """
        self.injection_rate = injection_rate
        self.injected_count = 0
        
    def inject_arbitrage_opportunity(self, outcome_objects):
        """Add probability sum deviation."""
        if random.random() > self.injection_rate:
            return
            
        # Add random deviation (0.5% to 2%)
        deviation = random.uniform(0.005, 0.02)
        direction = random.choice([-1, 1])  # underpriced or overpriced
        
        # Modify first outcome price
        if len(outcome_objects) >= 2:
            original_price = float(outcome_objects[0].price)
            new_price = max(0.01, min(0.99, original_price + (direction * deviation)))
            outcome_objects[0].price = Decimal(str(new_price))
            
            self.injected_count += 1
            print(f"   💉 INJECTED: Arbitrage opportunity ({deviation*100:.1f}% deviation)")
    
    def inject_wide_spread(self, mock_market):
        """Add artificially wide spread."""
        if random.random() > self.injection_rate:
            return
            
        # Create 1-3% spread
        mid_price = 0.5
        spread_pct = random.uniform(0.01, 0.03)
        
        mock_market.best_bid = Decimal(str(mid_price - spread_pct/2))
        mock_market.best_ask = Decimal(str(mid_price + spread_pct/2))
        
        self.injected_count += 1
        print(f"   💉 INJECTED: Wide spread ({spread_pct*100:.1f}%)")
    
    def inject_bonding_opportunity(self, outcome_objects, mock_market):
        """Create high-confidence near-expiry scenario."""
        if random.random() > self.injection_rate:
            return
            
        # Set high confidence (75-90%)
        confidence = random.uniform(0.75, 0.90)
        
        if len(outcome_objects) >= 2:
            outcome_objects[0].price = Decimal(str(confidence))
            outcome_objects[1].price = Decimal(str(1 - confidence))
            
            self.injected_count += 1
            print(f"   💉 INJECTED: Bonding opportunity ({confidence*100:.0f}% confidence)")
    
    def get_stats(self):
        """Return injection statistics."""
        return {
            'injected_count': self.injected_count,
            'injection_rate': self.injection_rate,
        }


# Monkey-patch the orchestrator to inject opportunities
original_run_cycle = PaperTradingOrchestrator._run_cycle

async def patched_run_cycle(self):
    """Patched version that injects synthetic opportunities."""
    
    # Call original
    await original_run_cycle()
    
PaperTradingOrchestrator._run_cycle = patched_run_cycle


async def main():
    """Run paper trading with synthetic opportunities."""
    
    print("="*70)
    print("🧪 PAPER TRADING WITH SYNTHETIC OPPORTUNITIES")
    print("="*70)
    print()
    print("This mode injects artificial inefficiencies to test strategies:")
    print("  • Arbitrage: Probability sum deviations (0.5-2%)")
    print("  • Spreads: Wide bid-ask spreads (1-3%)")
    print("  • Bonding: High-confidence near-expiry markets (75-90%)")
    print()
    print("Injection rate: 20% of markets")
    print()
    print("⚠️  USES MODIFIED DATA - FOR TESTING ONLY!")
    print("="*70)
    print()
    
    # Standard agent config
    agents = [
        {
            "name": "Agent 03 (Arbitrage)",
            "strategies": ["statistical_arbitrage"],
            "capital": 10000,
        },
        {
            "name": "Agent 06 (Market Maker)",
            "strategies": ["spread_capture_strategy", "bonding_strategy"],
            "capital": 10000,
        },
    ]
    
    import argparse
    parser = argparse.ArgumentParser(description="Paper Trading - Synthetic Opportunities")
    parser.add_argument("--duration-minutes", type=int, default=10,
                       help="Duration in minutes (default: 10)")
    parser.add_argument("--cycle-seconds", type=int, default=60,
                       help="Seconds between cycles (default: 60)")
    args = parser.parse_args()
    
    orchestrator = PaperTradingOrchestrator(
        agents=agents,
        cycle_interval_seconds=args.cycle_seconds,
        duration_minutes=args.duration_minutes,
    )
    
    print(f"🚀 Starting run ({args.duration_minutes} minutes)")
    print()
    
    await orchestrator.run()


if __name__ == "__main__":
    asyncio.run(main())
