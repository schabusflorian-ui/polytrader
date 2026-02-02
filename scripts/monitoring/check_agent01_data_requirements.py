#!/usr/bin/env python3
"""
Data availability checker for Agent 01 strategies.

Analyzes what data is available across markets and identifies data gaps
that prevent strategies from generating signals.
"""

import sys
from pathlib import Path
from collections import defaultdict
from typing import Dict, List, Any

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.core.models_polymarket import MarketStatus

setup_logging()
logger = get_logger(__name__)


class DataAvailabilityChecker:
    """Checks data availability for Agent 01 strategies."""
    
    # Strategy-specific data requirements
    STRATEGY_REQUIREMENTS = {
        "value_based_market_selection": {
            "min_ohlcv_bars": 0,  # Can work without OHLCV
            "requires_orderbook": False,
            "requires_category_priors": False,  # Optional
            "min_outcomes": 1,
        },
        "clear_win_detection": {
            "min_ohlcv_bars": 0,
            "requires_orderbook": False,
            "requires_category_priors": False,
            "min_outcomes": 2,  # Needs multiple outcomes
        },
        "momentum_value_strategy": {
            "min_ohlcv_bars": 20,  # Needs lookback period
            "requires_orderbook": False,
            "requires_category_priors": False,
            "min_outcomes": 1,
        },
        "mean_reversion_value_strategy": {
            "min_ohlcv_bars": 20,
            "requires_orderbook": False,
            "requires_category_priors": False,
            "min_outcomes": 1,
        },
        "time_decay_value_strategy": {
            "min_ohlcv_bars": 20,
            "requires_orderbook": False,
            "requires_category_priors": False,
            "min_outcomes": 1,
        },
    }
    
    def __init__(self):
        """Initialize checker."""
        self.database = get_database()
        self.stats: Dict[str, Any] = defaultdict(int)
        self.market_stats: List[Dict[str, Any]] = []
    
    def check_market_data(self, market, ohlcv_bars: List) -> Dict[str, Any]:
        """Check data availability for a single market.
        
        Args:
            market: Market instance.
            ohlcv_bars: List of OHLCV bars.
        
        Returns:
            Dictionary with data availability info.
        """
        market_info = {
            "market_id": market.id,
            "category": market.category,
            "liquidity": float(market.liquidity) if market.liquidity else 0,
            "outcome_count": len(market.outcomes),
            "ohlcv_bars": len(ohlcv_bars) if ohlcv_bars else 0,
            "has_valid_prices": False,
            "valid_price_count": 0,
        }
        
        # Check outcomes
        if market.outcomes:
            valid_prices = [
                o for o in market.outcomes
                if o.price and 0 < float(o.price) < 1
            ]
            market_info["has_valid_prices"] = len(valid_prices) > 0
            market_info["valid_price_count"] = len(valid_prices)
        
        # Check OHLCV data quality
        if ohlcv_bars and len(ohlcv_bars) > 0:
            market_info["ohlcv_timespan_hours"] = (
                (ohlcv_bars[-1].timestamp - ohlcv_bars[0].timestamp).total_seconds() / 3600
                if len(ohlcv_bars) > 1 else 0
            )
            market_info["ohlcv_oldest"] = ohlcv_bars[0].timestamp
            market_info["ohlcv_newest"] = ohlcv_bars[-1].timestamp
        else:
            market_info["ohlcv_timespan_hours"] = 0
            market_info["ohlcv_oldest"] = None
            market_info["ohlcv_newest"] = None
        
        # Check which strategies can run
        market_info["strategy_compatibility"] = {}
        for strategy_name, requirements in self.STRATEGY_REQUIREMENTS.items():
            compatible = True
            reasons = []
            
            # Check outcomes
            if market_info["outcome_count"] < requirements["min_outcomes"]:
                compatible = False
                reasons.append(f"need {requirements['min_outcomes']} outcomes, have {market_info['outcome_count']}")
            
            # Check OHLCV
            if market_info["ohlcv_bars"] < requirements["min_ohlcv_bars"]:
                compatible = False
                reasons.append(f"need {requirements['min_ohlcv_bars']} OHLCV bars, have {market_info['ohlcv_bars']}")
            
            # Check valid prices
            if not market_info["has_valid_prices"]:
                compatible = False
                reasons.append("no valid outcome prices")
            
            market_info["strategy_compatibility"][strategy_name] = {
                "compatible": compatible,
                "reasons": reasons,
            }
        
        return market_info
    
    def analyze_data_availability(self, sample_size: int = 1000):
        """Analyze data availability across markets.
        
        Args:
            sample_size: Number of markets to analyze (default 1000).
        """
        print("=" * 80)
        print("AGENT 01 DATA AVAILABILITY ANALYSIS")
        print("=" * 80)
        print()
        
        with self.database.session() as session:
            market_repo = MarketRepository(session)
            ohlcv_repo = OHLCVBarRepository(session)
            
            from polytrader.data.storage.models import MarketModel
            
            markets = session.query(MarketModel).filter(
                MarketModel.status == "open"
            ).limit(sample_size).all()
            
            print(f"Analyzing {len(markets)} open markets...")
            print()
            
            if len(markets) == 0:
                print("⚠️  No markets found!")
                return
            
            # Analyze each market
            for i, market in enumerate(markets, 1):
                if i % 100 == 0:
                    print(f"  Processed {i}/{len(markets)} markets...")
                
                # Get OHLCV data - need to specify an outcome_id or get first outcome
                # For diagnostic purposes, get bars for first outcome if available
                outcome_id = None
                if market.outcomes and len(market.outcomes) > 0:
                    outcome_id = market.outcomes[0].id
                
                ohlcv_bars = ohlcv_repo.get_recent(
                    market_id=market.id,
                    outcome_id=outcome_id,
                    limit=100,
                ) if outcome_id else []
                
                market_info = self.check_market_data(market, ohlcv_bars)
                self.market_stats.append(market_info)
                
                # Update aggregate stats
                self.stats["total_markets"] += 1
                self.stats["markets_with_outcomes"] += int(market_info["outcome_count"] > 0)
                self.stats["markets_with_valid_prices"] += int(market_info["has_valid_prices"])
                self.stats["markets_with_ohlcv"] += int(market_info["ohlcv_bars"] > 0)
                self.stats["markets_with_liquidity"] += int(market_info["liquidity"] > 0)
                
                # Count strategy compatibility
                for strategy_name, compat_info in market_info["strategy_compatibility"].items():
                    if compat_info["compatible"]:
                        self.stats[f"{strategy_name}_compatible"] += 1
                    else:
                        self.stats[f"{strategy_name}_incompatible"] += 1
        
        # Print summary
        self.print_summary()
    
    def print_summary(self):
        """Print data availability summary."""
        total = self.stats["total_markets"]
        if total == 0:
            print("No markets analyzed.")
            return
        
        print()
        print("=" * 80)
        print("DATA AVAILABILITY SUMMARY")
        print("=" * 80)
        print()
        
        print("Overall Data Availability:")
        print(f"  Total Markets: {total}")
        print(f"  Markets with Outcomes: {self.stats['markets_with_outcomes']} ({self.stats['markets_with_outcomes']/total*100:.1f}%)")
        print(f"  Markets with Valid Prices: {self.stats['markets_with_valid_prices']} ({self.stats['markets_with_valid_prices']/total*100:.1f}%)")
        print(f"  Markets with OHLCV Data: {self.stats['markets_with_ohlcv']} ({self.stats['markets_with_ohlcv']/total*100:.1f}%)")
        print(f"  Markets with Liquidity: {self.stats['markets_with_liquidity']} ({self.stats['markets_with_liquidity']/total*100:.1f}%)")
        print()
        
        print("Strategy Compatibility:")
        for strategy_name in self.STRATEGY_REQUIREMENTS.keys():
            compatible = self.stats.get(f"{strategy_name}_compatible", 0)
            incompatible = self.stats.get(f"{strategy_name}_incompatible", 0)
            total_strategy = compatible + incompatible
            if total_strategy > 0:
                pct = compatible / total_strategy * 100
                print(f"  {strategy_name.replace('_', ' ').title()}:")
                print(f"    Compatible: {compatible}/{total_strategy} ({pct:.1f}%)")
                print(f"    Incompatible: {incompatible}/{total_strategy} ({100-pct:.1f}%)")
        print()
        
        # Analyze OHLCV data distribution
        ohlcv_counts = [m["ohlcv_bars"] for m in self.market_stats if m["ohlcv_bars"] > 0]
        if ohlcv_counts:
            print("OHLCV Data Distribution:")
            print(f"  Markets with OHLCV: {len(ohlcv_counts)}")
            print(f"  Average bars per market: {sum(ohlcv_counts) / len(ohlcv_counts):.1f}")
            print(f"  Min bars: {min(ohlcv_counts)}")
            print(f"  Max bars: {max(ohlcv_counts)}")
            print(f"  Markets with >= 20 bars: {sum(1 for c in ohlcv_counts if c >= 20)} ({sum(1 for c in ohlcv_counts if c >= 20)/len(ohlcv_counts)*100:.1f}%)")
            print()
        
        # Analyze incompatibility reasons
        print("Top Incompatibility Reasons:")
        incompat_reasons = defaultdict(int)
        for market_info in self.market_stats:
            for strategy_name, compat_info in market_info["strategy_compatibility"].items():
                if not compat_info["compatible"]:
                    for reason in compat_info["reasons"]:
                        incompat_reasons[f"{strategy_name}: {reason}"] += 1
        
        for reason, count in sorted(incompat_reasons.items(), key=lambda x: x[1], reverse=True)[:10]:
            print(f"  {reason}: {count} markets")
        print()


def main():
    """Main entry point."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Check data availability for Agent 01 strategies")
    parser.add_argument(
        "--sample-size",
        type=int,
        default=1000,
        help="Number of markets to analyze (default: 1000)",
    )
    
    args = parser.parse_args()
    
    checker = DataAvailabilityChecker()
    checker.analyze_data_availability(sample_size=args.sample_size)


if __name__ == "__main__":
    main()
