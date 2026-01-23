#!/usr/bin/env python3
"""
Validation script for Agent 01 strategy diagnostics.

After fixes are applied, validates that:
- Strategies can generate at least 1 signal when tested with 20 markets
- Logging shows why markets are rejected (if any)
- Strategies work with available data
- Configurable thresholds from YAML are used
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories.market_repository import MarketRepository
from polytrader.data.storage.repositories.ohlcv_repository import OHLCVBarRepository
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.momentum_value_strategy import MomentumValueStrategy
from polytrader.signals.polymarket.strategies.mean_reversion_value_strategy import MeanReversionValueStrategy
from polytrader.signals.polymarket.strategies.time_decay_value_strategy import TimeDecayValueStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from polytrader.core.threshold_config import get_threshold_config
from polytrader.core.models_polymarket import MarketStatus
from decimal import Decimal
import pandas as pd

setup_logging()
logger = get_logger(__name__)


def validate_strategies():
    """Validate that all strategies meet success criteria."""
    print("=" * 80)
    print("AGENT 01 STRATEGY VALIDATION")
    print("=" * 80)
    print()
    
    database = get_database()
    threshold_config = get_threshold_config()
    
    # Initialize strategies with config thresholds
    strategies = {
        "value_based_market_selection": ValueBasedMarketSelection(
            use_config_thresholds=True,
        ),
        "clear_win_detection": ClearWinDetection(
            max_margin=0.15,
            min_probability=threshold_config.get_strategy("clear_win_detection", "min_probability", 0.75),
            min_liquidity=Decimal(str(threshold_config.get_strategy("clear_win_detection", "min_liquidity", 500))),
        ),
        "momentum_value_strategy": MomentumValueStrategy(
            min_edge_threshold=threshold_config.get_strategy("momentum_value_strategy", "min_edge_threshold", 0.005),
            min_liquidity=Decimal(str(threshold_config.get_strategy("momentum_value_strategy", "min_liquidity", 500))),
        ),
        "mean_reversion_value_strategy": MeanReversionValueStrategy(
            min_edge_threshold=threshold_config.get_strategy("mean_reversion_value_strategy", "min_edge_threshold", 0.005),
            min_liquidity=Decimal(str(threshold_config.get_strategy("mean_reversion_value_strategy", "min_liquidity", 500))),
        ),
        "time_decay_value_strategy": TimeDecayValueStrategy(
            min_edge_threshold=threshold_config.get_strategy("time_decay_value_strategy", "min_edge_threshold", 0.005),
            min_liquidity=Decimal(str(threshold_config.get_strategy("time_decay_value_strategy", "min_liquidity", 500))),
        ),
    }
    
    # Create context
    from polytrader.signals.polymarket.strategies.strategy_context import RiskLimits
    
    context = StrategyContext(
        account_equity=Decimal("10000"),
        available_capital=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        market_conditions=None,
    )
    
    # Get markets
    with database.session() as session:
        market_repo = MarketRepository(session)
        ohlcv_repo = OHLCVBarRepository(session)
        
        from polytrader.data.storage.models import MarketModel
        
        markets = session.query(MarketModel).filter(
            MarketModel.status == "open"
        ).limit(20).all()
        
        print(f"Testing with {len(markets)} markets")
        print()
        
        if len(markets) == 0:
            print("⚠️  No markets found!")
            return
        
        results = {}
        
        for strategy_name, strategy in strategies.items():
            print(f"\n{'─' * 80}")
            print(f"Testing: {strategy_name}")
            print(f"{'─' * 80}")
            
            signals_generated = 0
            markets_tested = 0
            rejection_reasons = {}
            
            for market in markets:
                try:
                    # Get OHLCV data
                    outcome_id = None
                    if market.outcomes and len(market.outcomes) > 0:
                        outcome_id = market.outcomes[0].id
                    
                    ohlcv_bars = ohlcv_repo.get_recent(
                        market_id=market.id,
                        outcome_id=outcome_id,
                        limit=100,
                    ) if outcome_id else []
                    
                    # Convert to DataFrame
                    ohlcv_data = None
                    if ohlcv_bars and len(ohlcv_bars) > 0:
                        ohlcv_data = pd.DataFrame([{
                            'timestamp': bar.timestamp,
                            'open': float(bar.open),
                            'high': float(bar.high),
                            'low': float(bar.low),
                            'close': float(bar.close),
                            'volume': float(bar.volume),
                        } for bar in ohlcv_bars])
                    
                    # Prepare market data
                    market_data = MarketData(
                        market=market,
                        all_outcomes=list(market.outcomes),
                        ohlcv=ohlcv_data,
                    )
                    
                    # Run strategy
                    result = strategy.analyze(market, market_data, context)
                    markets_tested += 1
                    
                    if result.signals and len(result.signals) > 0:
                        signals_generated += 1
                    else:
                        # Track rejection reason
                        if hasattr(result, "market_conditions") and result.market_conditions:
                            error = result.market_conditions.get("error") or list(result.market_conditions.keys())[0] if result.market_conditions else "unknown"
                            rejection_reasons[error] = rejection_reasons.get(error, 0) + 1
                
                except Exception as e:
                    logger.warning(
                        "validation_failed",
                        strategy=strategy_name,
                        market_id=market.id,
                        error=str(e),
                    )
            
            results[strategy_name] = {
                "signals_generated": signals_generated,
                "markets_tested": markets_tested,
                "rejection_reasons": rejection_reasons,
            }
            
            print(f"  Signals Generated: {signals_generated}/{markets_tested}")
            print(f"  Signal Rate: {signals_generated/markets_tested*100:.1f}%")
            if rejection_reasons:
                print(f"  Rejection Reasons:")
                for reason, count in sorted(rejection_reasons.items(), key=lambda x: x[1], reverse=True):
                    print(f"    {reason}: {count}")
        
        # Summary
        print()
        print("=" * 80)
        print("VALIDATION SUMMARY")
        print("=" * 80)
        print()
        
        all_passed = True
        for strategy_name, result in results.items():
            passed = result["signals_generated"] > 0
            status = "✅ PASS" if passed else "❌ FAIL"
            print(f"{status} {strategy_name}: {result['signals_generated']} signals")
            if not passed:
                all_passed = False
        
        print()
        if all_passed:
            print("✅ All strategies generated at least 1 signal!")
        else:
            print("⚠️  Some strategies did not generate signals. Review rejection reasons above.")
        
        return all_passed


if __name__ == "__main__":
    success = validate_strategies()
    sys.exit(0 if success else 1)
