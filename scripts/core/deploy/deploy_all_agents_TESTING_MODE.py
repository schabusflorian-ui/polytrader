#!/usr/bin/env python3
"""
Paper Trading Deployment - TESTING MODE

This version uses ULTRA-PERMISSIVE thresholds to generate signals for testing.
Uses real market data but relaxed criteria to validate the full trading pipeline.

⚠️  FOR TESTING ONLY - DO NOT USE IN PRODUCTION!
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from scripts.deploy_all_agents_paper_trading import PaperTradingOrchestrator
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry, register_strategy_from_class

# Import all strategy classes for re-registration with testing params
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import StatisticalArbitrageStrategy
from polytrader.signals.polymarket.strategies.spread_capture_strategy import SpreadCaptureStrategy
from polytrader.signals.polymarket.strategies.bonding_strategy import BondingStrategy
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelectionStrategy
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetectionStrategy

from decimal import Decimal


def register_testing_strategies():
    """
    Re-register key strategies with ULTRA-PERMISSIVE parameters for testing.
    
    This allows us to:
    1. See signals generated with real data
    2. Test the full paper trading pipeline
    3. Validate position management, PnL tracking, risk controls
    """
    
    registry = get_default_registry()
    
    print("🧪 REGISTERING STRATEGIES IN TESTING MODE")
    print("="*70)
    print("⚠️  ULTRA-PERMISSIVE THRESHOLDS - FOR TESTING ONLY!")
    print("="*70)
    print()
    
    # 1. Statistical Arbitrage - ULTRA LOW threshold
    register_strategy_from_class(
        registry=registry,
        strategy_class=StatisticalArbitrageStrategy,
        default_config={
            "min_deviation": 0.001,  # 0.1% deviation (was 2%)
            "min_liquidity": 1.0,    # $1 minimum (essentially no filter)
            "max_time_to_close_hours": 87600.0,  # 10 years (no time filter)
            "min_outcomes": 2,
        },
        name="statistical_arbitrage_testing",
        description="TESTING MODE: Statistical arbitrage with 0.1% threshold",
        tags=["arbitrage", "testing", "ultra-permissive", "agent03"],
    )
    print("✅ Statistical Arbitrage (0.1% threshold)")
    
    # 2. Spread Capture - Very permissive spreads
    register_strategy_from_class(
        registry=registry,
        strategy_class=SpreadCaptureStrategy,
        default_config={
            "min_spread_bps": 5,  # 0.05% spread (was 20bps)
            "min_liquidity": Decimal("10"),  # $10 minimum
            "target_inventory": Decimal("100"),
            "max_position_size": Decimal("500"),
            "inventory_risk_factor": Decimal("0.2"),
        },
        name="spread_capture_testing",
        description="TESTING MODE: Spread capture with 5bps threshold",
        tags=["market-making", "testing", "ultra-permissive", "agent06"],
    )
    print("✅ Spread Capture (5bps threshold)")
    
    # 3. Bonding Strategy - Very early settlement trades
    register_strategy_from_class(
        registry=registry,
        strategy_class=BondingStrategy,
        default_config={
            "min_probability": Decimal("0.70"),  # 70% confidence (was 95%)
            "max_hours_to_close": 720,  # 30 days (was 72 hours)
            "min_liquidity": Decimal("10"),  # $10 minimum
            "max_spread_bps": 200,  # 2% spread allowed (was 0.5%)
            "min_volume": Decimal("50"),  # $50 volume minimum
        },
        name="bonding_testing",
        description="TESTING MODE: Bonding with 70% confidence threshold",
        tags=["bonding", "testing", "ultra-permissive", "agent06"],
    )
    print("✅ Bonding Strategy (70% confidence)")
    
    # 4. Value Market Selection - Lower quality requirements
    register_strategy_from_class(
        registry=registry,
        strategy_class=ValueBasedMarketSelectionStrategy,
        default_config={
            "min_liquidity": Decimal("50"),  # $50 minimum
            "min_volume_24h": Decimal("100"),  # $100 volume
            "max_spread_pct": 0.05,  # 5% spread allowed (was 2%)
            "min_trades_24h": 5,  # 5 trades (was 20)
            "quality_threshold": 0.3,  # Low quality OK (was 0.6)
        },
        name="value_selection_testing",
        description="TESTING MODE: Value selection with low quality threshold",
        tags=["value", "testing", "ultra-permissive", "agent01"],
    )
    print("✅ Value Market Selection (30% quality)")
    
    # 5. Clear Win Detection - Lower confidence
    register_strategy_from_class(
        registry=registry,
        strategy_class=ClearWinDetectionStrategy,
        default_config={
            "min_probability": Decimal("0.65"),  # 65% confidence (was 85%)
            "min_liquidity": Decimal("50"),
            "max_spread_pct": 0.05,  # 5% spread
            "min_time_to_close_hours": 1,  # 1 hour minimum (was 24)
            "max_time_to_close_hours": 720,  # 30 days maximum
        },
        name="clear_win_testing",
        description="TESTING MODE: Clear win with 65% confidence threshold",
        tags=["value", "testing", "ultra-permissive", "agent01"],
    )
    print("✅ Clear Win Detection (65% confidence)")
    
    print()
    print("="*70)
    print("🧪 TESTING MODE STRATEGIES REGISTERED")
    print("="*70)
    print()
    print("These strategies will generate signals on real markets to test:")
    print("  • Signal generation pipeline")
    print("  • Paper trading execution")
    print("  • Position management")
    print("  • PnL tracking")
    print("  • Risk controls")
    print()
    print("⚠️  DO NOT USE IN PRODUCTION - THRESHOLDS ARE TOO AGGRESSIVE!")
    print()


async def main():
    """Run paper trading with testing-mode strategies."""
    
    # Register testing strategies
    register_testing_strategies()
    
    # Create agent configurations with testing strategies
    agents = [
        {
            "name": "Agent 03 (Arbitrage - TESTING)",
            "strategies": ["statistical_arbitrage_testing"],
            "capital": 10000,
        },
        {
            "name": "Agent 06 (Market Maker - TESTING)",
            "strategies": ["spread_capture_testing", "bonding_testing"],
            "capital": 10000,
        },
        {
            "name": "Agent 01 (Value Hunter - TESTING)",
            "strategies": ["value_selection_testing", "clear_win_testing"],
            "capital": 10000,
        },
    ]
    
    # Parse command line args
    import argparse
    parser = argparse.ArgumentParser(description="Paper Trading - Testing Mode")
    parser.add_argument("--duration-minutes", type=int, default=30,
                       help="Duration in minutes (default: 30)")
    parser.add_argument("--cycle-seconds", type=int, default=300,
                       help="Seconds between cycles (default: 300)")
    args = parser.parse_args()
    
    # Create orchestrator
    orchestrator = PaperTradingOrchestrator(
        agents=agents,
        cycle_interval_seconds=args.cycle_seconds,
        duration_minutes=args.duration_minutes,
    )
    
    print("🚀 Starting Paper Trading - TESTING MODE")
    print(f"   Duration: {args.duration_minutes} minutes")
    print(f"   Cycle interval: {args.cycle_seconds} seconds")
    print(f"   Agents: {len(agents)}")
    print()
    print("Expected: SIGNALS SHOULD BE GENERATED!")
    print()
    print("="*70)
    print()
    
    # Run
    await orchestrator.run()


if __name__ == "__main__":
    asyncio.run(main())
