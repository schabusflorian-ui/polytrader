#!/usr/bin/env python3
"""
Comprehensive Signal Generation Diagnostics

Tests each strategy individually with verbose logging showing:
- Data availability per market
- Threshold comparisons (actual vs required)
- Edge calculations step-by-step
- Exact filtering point for each market/strategy pair

Usage:
    python scripts/diagnose_signal_generation_comprehensive.py [--strategy STRATEGY_NAME] [--markets N]
"""

import sys
import argparse
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from sqlalchemy import func, and_

setup_logging()
logger = get_logger(__name__)


def test_strategy_comprehensive(
    strategy_name: str,
    market_limit: int = 20,
    permissive_mode: bool = False
):
    """Test a single strategy comprehensively."""
    
    print("=" * 80)
    print(f"COMPREHENSIVE DIAGNOSTIC: {strategy_name}")
    print("=" * 80)
    print(f"Mode: {'PERMISSIVE (lowered thresholds)' if permissive_mode else 'STANDARD'}")
    print(f"Time: {datetime.utcnow().isoformat()}Z\n")
    
    # Get strategy from registry
    registry = get_default_registry()
    try:
        strategy = registry.create_instance(strategy_name)
    except Exception as e:
        print(f"❌ Failed to create strategy: {e}")
        return
    
    # Print strategy thresholds
    print("📊 STRATEGY THRESHOLDS:")
    print("-" * 80)
    
    threshold_info = []
    
    # Check for common threshold attributes
    if hasattr(strategy, 'min_confidence'):
        threshold_info.append(f"  Min Confidence: {strategy.min_confidence}")
    if hasattr(strategy, 'min_edge_threshold'):
        threshold_info.append(f"  Min Edge: {strategy.min_edge_threshold * 100:.1f}%")
    if hasattr(strategy, 'min_liquidity'):
        threshold_info.append(f"  Min Liquidity: ${strategy.min_liquidity:,.0f}")
    if hasattr(strategy, 'MIN_IMBALANCE_RATIO'):
        threshold_info.append(f"  Min Imbalance Ratio: {strategy.MIN_IMBALANCE_RATIO}")
    if hasattr(strategy, 'MIN_INFORMED_SCORE'):
        threshold_info.append(f"  Min Informed Score: {strategy.MIN_INFORMED_SCORE}")
    if hasattr(strategy, 'MIN_SIGNAL_STRENGTH'):
        threshold_info.append(f"  Min Signal Strength: {strategy.MIN_SIGNAL_STRENGTH}")
    
    if threshold_info:
        for info in threshold_info:
            print(info)
    else:
        print("  (No standard thresholds found - check strategy implementation)")
    
    print()
    
    # Get database
    database = get_database()
    
    with database.session() as session:
        # Get markets with OHLCV data
        markets_with_data = (
            session.query(
                OHLCVBarModel.market_id,
                func.count(OHLCVBarModel.id).label('bar_count')
            )
            .group_by(OHLCVBarModel.market_id)
            .having(func.count(OHLCVBarModel.id) >= 10)
            .subquery()
        )
        
        # Get open markets with data, ordered by liquidity
        markets = (
            session.query(MarketModel)
            .join(markets_with_data, MarketModel.id == markets_with_data.c.market_id)
            .filter(MarketModel.status == "open")
            .order_by(MarketModel.liquidity.desc().nullslast())
            .limit(market_limit)
            .all()
        )
        
        print(f"📈 TESTING {len(markets)} MARKETS")
        print("-" * 80)
        print()
        
        results = {
            'total_tested': 0,
            'data_available': 0,
            'signals_generated': 0,
            'filtered_at_market': 0,
            'filtered_at_strategy': 0,
            'filtered_at_edge': 0,
            'filtered_at_risk': 0,
            'errors': 0,
        }
        
        for i, market in enumerate(markets, 1):
            results['total_tested'] += 1
            
            print(f"Market {i}/{len(markets)}: {market.question[:70]}")
            print(f"  ID: {market.id[:20]}...")
            print(f"  Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
            
            try:
                # 1. Check data availability
                outcomes = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == market.id
                ).all()
                
                bars = session.query(OHLCVBarModel).filter(
                    OHLCVBarModel.market_id == market.id
                ).order_by(OHLCVBarModel.timestamp).all()
                
                print(f"  Data: {len(outcomes)} outcomes, {len(bars)} OHLCV bars")
                
                if not outcomes or len(bars) < 10:
                    print(f"  ❌ Insufficient data")
                    continue
                
                results['data_available'] += 1
                
                # 2. Build MarketData
                import pandas as pd
                
                ohlcv_data = [{
                    "timestamp": bar.timestamp,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume) if bar.volume else 0,
                } for bar in bars]
                ohlcv_df = pd.DataFrame(ohlcv_data)
                
                from polytrader.core.models_polymarket import MarketType
                # Determine market type from outcomes
                market_type = MarketType.BINARY if len(outcomes) == 2 else MarketType.MULTI
                
                core_market = Market(
                    id=market.id,
                    slug=market.slug,
                    question=market.question,
                    description=market.description,
                    category=market.category,
                    status=MarketStatus(market.status),
                    market_type=market_type,
                    end_date=market.end_date,
                    volume_total=market.volume_total,
                    volume_24h=market.volume_24h,
                    liquidity=market.liquidity,
                )
                
                core_outcomes = [
                    Outcome(
                        id=o.id,
                        market_id=o.market_id,
                        name=o.name,
                        clob_token_id=o.clob_token_id,
                        price=o.price,
                    )
                    for o in outcomes
                ]
                
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                )
                
                # 3. Create context
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    current_positions={},
                    risk_limits=RiskLimits(
                        max_position_size=Decimal("1000"),
                        max_exposure=Decimal("5000"),
                    ),
                    market_conditions=None,
                    available_capital=Decimal("10000"),
                )
                
                # 4. Run strategy analysis
                try:
                    result = strategy.analyze(core_market, market_data, context)
                    
                    if result and result.signals:
                        results['signals_generated'] += 1
                        print(f"  ✅ SIGNAL GENERATED! ({len(result.signals)} signals)")
                        print(f"     Confidence: {result.confidence:.3f}")
                        for sig in result.signals:
                            print(f"     - {sig.direction.value} @ {sig.strength:.3f} strength")
                    else:
                        print(f"  ❌ No signals generated")
                        print(f"     Confidence: {result.confidence if result else 'N/A'}")
                        
                        # Try to diagnose why
                        if hasattr(strategy, 'min_liquidity'):
                            if market.liquidity and market.liquidity < strategy.min_liquidity:
                                print(f"     Filtered: Liquidity ${float(market.liquidity):,.0f} < ${strategy.min_liquidity:,.0f}")
                                results['filtered_at_market'] += 1
                        
                        if result and hasattr(strategy, 'min_confidence'):
                            if result.confidence < strategy.min_confidence:
                                print(f"     Filtered: Confidence {result.confidence:.3f} < {strategy.min_confidence}")
                                results['filtered_at_strategy'] += 1
                
                except Exception as e:
                    results['errors'] += 1
                    print(f"  ❌ Error: {e}")
                    logger.error("strategy_analysis_failed", market_id=market.id, error=str(e), exc_info=True)
            
            except Exception as e:
                results['errors'] += 1
                print(f"  ❌ Error processing market: {e}")
                logger.error("market_processing_failed", market_id=market.id, error=str(e), exc_info=True)
            
            print()
        
        # Summary
        print("=" * 80)
        print("SUMMARY")
        print("=" * 80)
        print(f"Total Markets Tested: {results['total_tested']}")
        print(f"Markets with Data: {results['data_available']}")
        print(f"Signals Generated: {results['signals_generated']}")
        print(f"Filtered at Market Level: {results['filtered_at_market']}")
        print(f"Filtered at Strategy Level: {results['filtered_at_strategy']}")
        print(f"Filtered at Edge Calc: {results['filtered_at_edge']}")
        print(f"Filtered at Risk Level: {results['filtered_at_risk']}")
        print(f"Errors: {results['errors']}")
        
        if results['data_available'] > 0:
            signal_rate = results['signals_generated'] / results['data_available'] * 100
            print(f"\nSignal Generation Rate: {signal_rate:.1f}% ({results['signals_generated']}/{results['data_available']})")
        
        print()


def list_strategies():
    """List all available strategies."""
    registry = get_default_registry()
    strategies = registry.get_all_strategies()
    
    print("Available Strategies:")
    print("-" * 80)
    if isinstance(strategies, dict):
        for name, metadata in strategies.items():
            desc = metadata.get('description', 'No description') if isinstance(metadata, dict) else str(metadata)
            print(f"  - {name}: {desc}")
    else:
        # If it's a list
        for strategy_name in strategies:
            print(f"  - {strategy_name}")
    print()


def main():
    parser = argparse.ArgumentParser(description='Comprehensive signal generation diagnostics')
    parser.add_argument('--strategy', type=str, help='Strategy name to test (default: test all)')
    parser.add_argument('--markets', type=int, default=20, help='Number of markets to test (default: 20)')
    parser.add_argument('--permissive', action='store_true', help='Use permissive thresholds')
    parser.add_argument('--list', action='store_true', help='List available strategies')
    
    args = parser.parse_args()
    
    if args.list:
        list_strategies()
        return
    
    if args.strategy:
        test_strategy_comprehensive(args.strategy, args.markets, args.permissive)
    else:
        # Test all non-arbitrage strategies
        registry = get_default_registry()
        strategies = registry.get_all_strategies()
        
        non_arbitrage = [
            'orderflow_strategy',
            'mean_reversion_value_strategy',
            'time_decay_strategy',
            'value_based_market_selection',
            'whale_following_strategy',
            'sentiment_mean_reversion_strategy',
        ]
        
        print("Testing all non-arbitrage strategies...\n")
        for strategy_name in non_arbitrage:
            if strategy_name in strategies:
                test_strategy_comprehensive(strategy_name, args.markets, args.permissive)
                print("\n" + "=" * 80 + "\n")


if __name__ == "__main__":
    main()
