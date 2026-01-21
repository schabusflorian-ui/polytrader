#!/usr/bin/env python3
"""
Diagnose Signal Generation Issues

Analyzes why strategies aren't generating signals by testing each strategy
with actual market data and logging detailed execution information.

Usage:
    python scripts/diagnose_signal_generation.py
"""

import asyncio
import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import get_logger, setup_logging
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from polytrader.data.polymarket.gamma_client import GammaClient
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits

setup_logging()
logger = get_logger(__name__)


async def test_strategy_with_market(strategy, strategy_name: str, market_dict: dict, market_num: int):
    """Test a single strategy with a single market and log detailed information."""
    
    try:
        # Extract market info
        market_id = market_dict.get('id', 'unknown')
        question = market_dict.get('question', market_dict.get('title', 'Unknown'))
        
        print(f"\n  Testing market {market_num}: {question[:60]}")
        print(f"    Market ID: {market_id}")
        
        # Log market data available
        print(f"    Market data keys: {list(market_dict.keys())[:10]}")
        
        # Create mock market object with all fields
        class MockMarket:
            def __init__(self, data):
                # Core fields
                self.id = data.get('id', 'unknown')
                self.question = data.get('question', data.get('title', 'Unknown'))
                self.description = data.get('description', '')
                
                # Numeric fields as Decimal
                self.volume = Decimal(str(data.get('volume', 0)))
                self.liquidity = Decimal(str(data.get('liquidity', 0)))
                
                # Date fields
                self.end_date = data.get('endDate', data.get('end_date'))
                self.end_date_iso = data.get('endDate', data.get('end_date'))
                self.start_date = data.get('startDate', data.get('start_date'))
                
                # Status fields
                self.active = data.get('active', True)
                self.closed = data.get('closed', False)
                self.archived = data.get('archived', False)
                
                # Category
                self.category = data.get('category', 'unknown')
                
                # Outcomes - parse JSON strings if needed
                import json
                
                outcomes_raw = data.get('outcomes', [])
                clobTokenIds_raw = data.get('clobTokenIds', [])
                outcomePrices_raw = data.get('outcomePrices', [])
                
                # Parse JSON strings
                outcomes_list = json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw
                token_ids = json.loads(clobTokenIds_raw) if isinstance(clobTokenIds_raw, str) else clobTokenIds_raw
                prices = json.loads(outcomePrices_raw) if isinstance(outcomePrices_raw, str) else outcomePrices_raw
                
                # Create outcome dicts
                self.outcomes = []
                if token_ids and outcomes_list:
                    for i, (tid, name) in enumerate(zip(token_ids, outcomes_list)):
                        price = prices[i] if prices and i < len(prices) else 0.5
                        self.outcomes.append({
                            'id': str(tid),
                            'name': str(name),
                            'price': float(price),
                        })
                
                # Prices
                self.best_ask = Decimal(str(data.get('bestAsk', 0))) if data.get('bestAsk') else None
                self.best_bid = Decimal(str(data.get('bestBid', 0))) if data.get('bestBid') else None
                
                # Add all other fields dynamically
                for key, value in data.items():
                    if not hasattr(self, key):
                        setattr(self, key, value)
        
        mock_market = MockMarket(market_dict)
        print(f"    Mock market attributes: {[a for a in dir(mock_market) if not a.startswith('_')][:15]}")
        
        # Create market data
        market_data = MarketData(
            market=mock_market,
        )
        
        # CRITICAL FIX: Convert dict outcomes to Outcome objects
        # This is what ALL strategies check for first!
        if mock_market.outcomes:
            from polytrader.core.models_polymarket import Outcome
            outcome_objects = []
            for outcome_dict in mock_market.outcomes:
                # Create proper Outcome object
                outcome = Outcome(
                    id=str(outcome_dict.get('id', 'unknown')),
                    market_id=mock_market.id,
                    name=outcome_dict.get('name', 'Unknown'),
                    clob_token_id=outcome_dict.get('id'),  # Token ID
                    price=Decimal(str(outcome_dict.get('price', 0.5))),
                )
                outcome_objects.append(outcome)
            
            # SET IT! This is what was missing - enables ALL strategies
            market_data.all_outcomes = outcome_objects
        
        # Create risk limits
        risk_limits = RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("3000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.15"),
        )
        
        # Create context
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits=risk_limits,
            available_capital=Decimal("10000"),
        )
        
        print(f"    Calling strategy.analyze(market, market_data, context)...")
        
        # Analyze with detailed error catching
        try:
            # Check if analyze is async or sync
            import inspect
            if inspect.iscoroutinefunction(strategy.analyze):
                result = await strategy.analyze(mock_market, market_data, context)
            else:
                result = strategy.analyze(mock_market, market_data, context)
            
            if result:
                print(f"    ✓ Result received:")
                print(f"      - Signals: {len(result.signals)} signal(s)")
                print(f"      - Confidence: {result.confidence}")
                if hasattr(result, 'market_conditions'):
                    print(f"      - Market conditions: {result.market_conditions}")
                if hasattr(result, 'metadata') and result.metadata:
                    print(f"      - Metadata keys: {list(result.metadata.keys())[:5]}")
                
                if result.signals and len(result.signals) > 0:
                    print(f"    🎯 SIGNAL GENERATED: {len(result.signals)} signal(s)")
                    for sig in result.signals[:3]:  # Show first 3
                        print(f"       - {sig.direction.name if hasattr(sig, 'direction') else sig}")
                    return True
                else:
                    print(f"    ℹ️  No signals (empty list)")
            else:
                print(f"    ⚠️  No result returned (None)")
        
        except Exception as e:
            print(f"    ❌ Error in analyze(): {type(e).__name__}: {str(e)}")
            import traceback
            print(f"    Traceback: {traceback.format_exc()[:500]}")
        
        return False
        
    except Exception as e:
        print(f"    ❌ Error setting up test: {type(e).__name__}: {str(e)}")
        return False


async def diagnose_all_strategies():
    """Test all strategies with real market data and log why they don't generate signals."""
    
    print("\n" + "="*70)
    print(" "*15 + "SIGNAL GENERATION DIAGNOSTICS")
    print("="*70)
    
    # Initialize
    database = get_database()
    gamma_client = GammaClient()
    registry = get_default_registry()
    
    # Register all agents
    print("\n📝 Registering all agents...")
    try:
        from polytrader.signals.polymarket.strategies.register_agent04_strategies import register_agent04_strategies
        from polytrader.signals.polymarket.strategies.register_agent06_strategies import register_agent06_strategies
        from polytrader.signals.polymarket.strategies.register_sentiment_strategies import register_sentiment_strategies
        from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import register_arbitrage_strategies
        from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
        
        register_agent04_strategies(registry)
        register_agent06_strategies(registry)
        register_sentiment_strategies(registry)
        register_arbitrage_strategies(registry)
        register_value_hunter_strategies(registry)
        print("✓ All agents registered")
    except Exception as e:
        print(f"⚠️  Warning: {e}")
    
    # Get all strategies
    all_metadata = registry.get_all_strategies()
    print(f"\n📊 Testing {len(all_metadata)} strategies")
    
    # Fetch markets
    print(f"\n📥 Fetching markets from Gamma API...")
    try:
        markets = gamma_client.get_markets(status='open', limit=10)
        print(f"✓ Fetched {len(markets)} markets")
    except Exception as e:
        print(f"❌ Failed to fetch markets: {e}")
        return
    
    if not markets:
        print("❌ No markets available for testing")
        return
    
    # Test each strategy
    results = {}
    
    for metadata in all_metadata:
        strategy_name = metadata.name
        print(f"\n{'='*70}")
        print(f"🧪 Testing: {strategy_name}")
        print(f"   Description: {metadata.description[:80]}...")
        print(f"   Tags: {metadata.tags}")
        
        try:
            # Instantiate strategy
            print(f"   Instantiating strategy...")
            strategy = registry.create_instance(strategy_name)
            print(f"   ✓ Strategy instantiated successfully")
            
            # Test with 3 markets
            signals_generated = 0
            for i, market in enumerate(markets[:3], 1):
                signal = await test_strategy_with_market(strategy, strategy_name, market, i)
                if signal:
                    signals_generated += 1
            
            results[strategy_name] = {
                'success': True,
                'signals': signals_generated,
                'markets_tested': 3,
            }
            
            if signals_generated > 0:
                print(f"\n   ✅ Strategy generated {signals_generated} signal(s)")
            else:
                print(f"\n   ⚠️  Strategy generated 0 signals from {3} markets")
        
        except Exception as e:
            print(f"\n   ❌ Failed to test strategy: {type(e).__name__}: {str(e)}")
            results[strategy_name] = {
                'success': False,
                'error': str(e),
            }
    
    # Summary
    print(f"\n{'='*70}")
    print(" "*25 + "SUMMARY")
    print(f"{'='*70}")
    
    total_tested = len(results)
    successful = sum(1 for r in results.values() if r.get('success', False))
    total_signals = sum(r.get('signals', 0) for r in results.values() if r.get('success', False))
    
    print(f"\n📊 Statistics:")
    print(f"   Strategies tested: {total_tested}")
    print(f"   Successful tests: {successful}")
    print(f"   Failed tests: {total_tested - successful}")
    print(f"   Total signals generated: {total_signals}")
    
    print(f"\n📈 Strategies by signal generation:")
    
    # Strategies that generated signals
    with_signals = [(name, r['signals']) for name, r in results.items() if r.get('signals', 0) > 0]
    if with_signals:
        print(f"\n   ✅ Generated signals ({len(with_signals)}):")
        for name, count in sorted(with_signals, key=lambda x: x[1], reverse=True):
            print(f"      - {name}: {count} signals")
    else:
        print(f"\n   ⚠️  No strategies generated signals")
    
    # Strategies that didn't generate signals but ran successfully
    no_signals = [name for name, r in results.items() if r.get('success') and r.get('signals', 0) == 0]
    if no_signals:
        print(f"\n   ℹ️  No signals ({len(no_signals)}):")
        for name in no_signals[:10]:
            print(f"      - {name}")
        if len(no_signals) > 10:
            print(f"      ... and {len(no_signals) - 10} more")
    
    # Failed strategies
    failed = [name for name, r in results.items() if not r.get('success', True)]
    if failed:
        print(f"\n   ❌ Failed to test ({len(failed)}):")
        for name in failed:
            error = results[name].get('error', 'Unknown error')
            print(f"      - {name}: {error[:80]}")
    
    print(f"\n{'='*70}")
    
    if total_signals == 0:
        print(f"\n⚠️  DIAGNOSIS: No signals generated")
        print(f"\nPossible reasons:")
        print(f"  1. Strategies require historical data not available")
        print(f"  2. Market data model is incomplete (missing required attributes)")
        print(f"  3. Strategy conditions are too strict for current markets")
        print(f"  4. Data pipelines (OHLCV, orderbook, whale tracker) not connected")
        print(f"\nNext steps:")
        print(f"  1. Check data pipeline status: python scripts/check_data_pipelines.py")
        print(f"  2. Review strategy requirements vs available data")
        print(f"  3. Add more detailed logging inside strategy analyze() methods")
    else:
        print(f"\n✅ SUCCESS: {total_signals} signals generated by {len(with_signals)} strategies")


async def main():
    """Main entry point."""
    try:
        await diagnose_all_strategies()
        return 0
    except Exception as e:
        print(f"\n❌ Fatal error: {str(e)}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
