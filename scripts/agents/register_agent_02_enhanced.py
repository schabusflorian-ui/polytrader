"""
Register Agent 02 Enhanced Strategies.

Registers all enhanced strategies with the strategy registry so they can be used
in backtesting and paper trading.
"""

import sys
from pathlib import Path
from decimal import Decimal

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger
from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
from polytrader.signals.polymarket.strategies.contrarian_strategy_enhanced import (
    ContrarianStrategyEnhanced
)
from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_enhanced import (
    SentimentMeanReversionEnhanced
)

logger = get_logger(__name__)


def register_enhanced_strategies():
    """Register all Agent 02 enhanced strategies."""
    
    print("\n" + "="*60)
    print("REGISTERING AGENT 02 ENHANCED STRATEGIES")
    print("="*60 + "\n")
    
    registry = StrategyRegistry()
    registered_count = 0
    
    # Strategy 1: Enhanced Contrarian Strategy
    print("📝 Registering Enhanced Contrarian Strategy...")
    try:
        contrarian_enhanced = ContrarianStrategyEnhanced(
            base_extreme_threshold_high=0.75,
            base_extreme_threshold_low=0.25,
            use_dynamic_thresholds=True,
            require_rsi_confirmation=False,
            require_volume_confirmation=True,
            min_liquidity=Decimal("1000"),
            use_adaptive_parameters=True,
        )
        
        registry.register(
            name="contrarian_enhanced",
            strategy_class=ContrarianStrategyEnhanced,
            description="Enhanced contrarian reversal strategy with dynamic thresholds and adaptive parameters",
            tags=["sentiment", "contrarian", "mean-reversion", "agent02", "enhanced"],
            default_config={
                "base_extreme_threshold_high": 0.75,
                "base_extreme_threshold_low": 0.25,
                "use_dynamic_thresholds": True,
                "require_volume_confirmation": True,
                "min_liquidity": "1000",
                "use_adaptive_parameters": True,
            }
        )
        
        registered_count += 1
        print("   ✅ Registered: contrarian_enhanced")
    except Exception as e:
        print(f"   ❌ Failed to register contrarian_enhanced: {str(e)}")
    
    # Strategy 2: Enhanced Mean Reversion Strategy  
    print("\n📝 Registering Enhanced Mean Reversion Strategy...")
    try:
        mean_reversion_enhanced = SentimentMeanReversionEnhanced(
            lookback_period=20,
            base_std_multiplier=1.8,
            use_dynamic_bands=True,
            min_z_score=1.0,
            require_regime_filter=True,
            adx_threshold=20.0,
            require_sentiment_alignment=False,
            min_liquidity=Decimal("1000"),
            use_adaptive_parameters=True,
        )
        
        registry.register(
            name="sentiment_mean_reversion_enhanced",
            strategy_class=SentimentMeanReversionEnhanced,
            description="Enhanced sentiment mean reversion strategy with ADX regime filter and dynamic bands",
            tags=["sentiment", "mean-reversion", "bollinger-bands", "agent02", "enhanced"],
            default_config={
                "lookback_period": 20,
                "base_std_multiplier": 1.8,
                "use_dynamic_bands": True,
                "min_z_score": 1.0,
                "require_regime_filter": True,
                "adx_threshold": 20.0,
                "min_liquidity": "1000",
                "use_adaptive_parameters": True,
            }
        )
        
        registered_count += 1
        print("   ✅ Registered: sentiment_mean_reversion_enhanced")
    except Exception as e:
        print(f"   ❌ Failed to register sentiment_mean_reversion_enhanced: {str(e)}")
    
    # Summary
    print("\n" + "="*60)
    print(f"REGISTRATION COMPLETE: {registered_count}/2 strategies registered")
    print("="*60 + "\n")
    
    if registered_count == 2:
        print("✅ All enhanced strategies registered successfully!")
        print("\nNext steps:")
        print("1. Run backtests: python scripts/backtest_agent_02_enhanced.py")
        print("2. Deploy to paper trading: python scripts/agent_02_paper_trading_enhanced.py")
        return True
    else:
        print("⚠️  Some strategies failed to register. Please review errors above.")
        return False


def list_registered_strategies():
    """List all registered strategies."""
    print("\n" + "="*60)
    print("REGISTERED STRATEGIES")
    print("="*60 + "\n")
    
    registry = StrategyRegistry()
    all_strategies = registry.list_all()
    
    agent_02_strategies = [
        s for s in all_strategies
        if "agent02" in s.get("tags", []) or "agent_02" in s.get("tags", [])
    ]
    
    if not agent_02_strategies:
        print("No Agent 02 strategies found in registry")
        return
    
    print(f"Found {len(agent_02_strategies)} Agent 02 strategies:\n")
    
    for strategy in agent_02_strategies:
        print(f"📊 {strategy['name']}")
        print(f"   Description: {strategy.get('description', 'N/A')}")
        print(f"   Tags: {', '.join(strategy.get('tags', []))}")
        print()


def main():
    """Main registration function."""
    success = register_enhanced_strategies()
    
    if success:
        print("\n" + "-"*60)
        list_registered_strategies()


if __name__ == "__main__":
    main()
