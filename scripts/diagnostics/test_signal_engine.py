#!/usr/bin/env python3
"""
Component Test: Signal Engine

Tests:
1. Strategy registration
2. Strategy initialization
3. Single market signal generation
4. Market data availability for signals
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel
from polytrader.core.logging import get_logger

logger = get_logger(__name__)


def test_strategy_registration():
    """Test that strategies are properly registered."""
    print("\n" + "=" * 60)
    print("1. STRATEGY REGISTRATION TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.strategies.strategy_registry import StrategyRegistry
        
        registry = StrategyRegistry()
        
        # Register strategies like TradePlanner does
        strategies_registered = []
        
        # Agent 08: Time decay
        try:
            from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
            registry.register(
                strategy_class=TimeDecayStrategy,
                default_config={"min_signal_strength": 0.6},
                description="Time decay strategy",
                tags=["time-decay", "agent-08"],
            )
            strategies_registered.append("TimeDecayStrategy")
        except Exception as e:
            print(f"  ⚠ TimeDecayStrategy registration failed: {e}")
        
        # Agent 01: Value Hunter
        try:
            from polytrader.signals.polymarket.strategies.register_value_hunter_strategies import register_value_hunter_strategies
            register_value_hunter_strategies(registry)
            strategies_registered.append("ValueHunterStrategies")
        except Exception as e:
            print(f"  ⚠ ValueHunter registration failed: {e}")
        
        # Agent 02: Sentiment
        try:
            from polytrader.signals.polymarket.strategies.register_sentiment_strategies import register_sentiment_strategies
            register_sentiment_strategies(registry)
            strategies_registered.append("SentimentStrategies")
        except Exception as e:
            print(f"  ⚠ Sentiment registration failed: {e}")
        
        # Agent 03: Arbitrage
        try:
            from polytrader.signals.polymarket.strategies.register_arbitrage_strategies import register_arbitrage_strategies
            register_arbitrage_strategies(registry)
            strategies_registered.append("ArbitrageStrategies")
        except Exception as e:
            print(f"  ⚠ Arbitrage registration failed: {e}")
        
        # List all registered strategies
        registered_names = list(registry._strategies.keys())
        
        print(f"\nRegistered Strategies ({len(registered_names)}):")
        for name in sorted(registered_names):
            print(f"  - {name}")
        
        if len(registered_names) == 0:
            print("\n✗ No strategies registered!")
            return False
        
        print(f"\n✓ {len(registered_names)} strategies registered successfully")
        return True
        
    except Exception as e:
        print(f"✗ Strategy registration test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_signal_engine_initialization():
    """Test SignalEngine initialization."""
    print("\n" + "=" * 60)
    print("2. SIGNAL ENGINE INITIALIZATION TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        
        db = get_database()
        engine = SignalEngine(
            database=db,
            max_workers=4,
            enable_caching=True,
            persist_results=False,  # Don't persist for testing
        )
        
        print(f"SignalEngine initialized:")
        print(f"  max_workers: {engine.max_workers}")
        print(f"  enable_caching: {engine.enable_caching}")
        print(f"  cache_ttl_seconds: {engine.cache_ttl_seconds}")
        print(f"  persist_results: {engine.persist_results}")
        
        print("\n✓ SignalEngine initialized successfully")
        return True
        
    except Exception as e:
        print(f"✗ SignalEngine initialization FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_market_data_loading():
    """Test market data loading for signal generation."""
    print("\n" + "=" * 60)
    print("3. MARKET DATA LOADING TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        from polytrader.core.models_polymarket import Market, MarketStatus, Outcome
        from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository
        from sqlalchemy import text
        
        db = get_database()
        engine = SignalEngine(database=db, persist_results=False)
        
        # Find a market with OHLCV data
        with db.session() as session:
            # Get a market that has recent OHLCV data
            result = session.execute(text("""
                SELECT DISTINCT m.id, m.slug, m.question, m.liquidity, m.volume_24h,
                       m.category, m.status, m.end_date
                FROM markets m
                JOIN ohlcv_bars o ON m.id = o.market_id
                WHERE m.status = 'open'
                ORDER BY m.volume_24h DESC NULLS LAST
                LIMIT 1
            """)).fetchone()
            
            if not result:
                print("⚠ No open market with OHLCV data found")
                print("  → Signal generation requires OHLCV data")
                return False
            
            market_id = result[0]
            
            # Get outcomes for this market
            outcomes = session.execute(text("""
                SELECT id, market_id, name, clob_token_id, price
                FROM outcomes
                WHERE market_id = :market_id
            """), {"market_id": market_id}).fetchall()
            
            print(f"Found market with OHLCV data:")
            print(f"  ID: {market_id}")
            print(f"  Question: {result[2][:60]}...")
            print(f"  Liquidity: ${result[3]:,.2f}" if result[3] else "  Liquidity: N/A")
            print(f"  Outcomes: {len(outcomes)}")
            
            # Create Outcome objects first
            outcome_list = []
            for outcome_row in outcomes:
                outcome = Outcome(
                    id=outcome_row[0],
                    market_id=outcome_row[1],
                    name=outcome_row[2],
                    clob_token_id=outcome_row[3],
                    price=outcome_row[4],
                )
                outcome_list.append(outcome)
            
            # Create Market object with outcomes
            market = Market(
                id=market_id,
                slug=result[1] or "",
                question=result[2] or "",
                description="",
                category=result[5],
                status=MarketStatus(result[6]) if result[6] else MarketStatus.OPEN,
                end_date=result[7],
                liquidity=result[3],
                volume_24h=result[4],
                outcomes=outcome_list,
            )
        
        # Test market data loading
        print("\nLoading market data...")
        market_data = engine._get_market_data(market)
        
        if market_data:
            print(f"\n✓ Market data loaded:")
            print(f"  OHLCV bars: {len(market_data.ohlcv) if market_data.ohlcv is not None else 'None'}")
            print(f"  Has indicators: {market_data.indicators is not None}")
            print(f"  Has orderbook: {market_data.orderbook is not None}")
            print(f"  All outcomes: {len(market_data.all_outcomes) if market_data.all_outcomes else 0}")
            
            if market_data.ohlcv is not None and len(market_data.ohlcv) > 0:
                latest = market_data.ohlcv.iloc[-1]
                print(f"  Latest OHLCV: {latest.name}")
            else:
                print("  ⚠ No OHLCV data in market_data")
        else:
            print("\n✗ Failed to load market data")
            return False
        
        return True
        
    except Exception as e:
        print(f"✗ Market data loading test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_single_strategy_execution():
    """Test executing a single strategy on a market."""
    print("\n" + "=" * 60)
    print("4. SINGLE STRATEGY EXECUTION TEST")
    print("=" * 60)
    
    try:
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
        from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
        from polytrader.core.models_polymarket import Market, MarketStatus, Outcome
        from sqlalchemy import text
        
        db = get_database()
        engine = SignalEngine(database=db, persist_results=False)
        
        # Find a market with OHLCV data
        with db.session() as session:
            result = session.execute(text("""
                SELECT DISTINCT m.id, m.slug, m.question, m.liquidity, m.volume_24h,
                       m.category, m.status, m.end_date
                FROM markets m
                JOIN ohlcv_bars o ON m.id = o.market_id
                WHERE m.status = 'open'
                AND m.liquidity > 500
                ORDER BY m.volume_24h DESC NULLS LAST
                LIMIT 1
            """)).fetchone()
            
            if not result:
                print("⚠ No suitable market found for strategy test")
                return False
            
            market_id = result[0]
            
            # Get outcomes
            outcomes = session.execute(text("""
                SELECT id, market_id, name, clob_token_id, price
                FROM outcomes
                WHERE market_id = :market_id
            """), {"market_id": market_id}).fetchall()
            
            # Create Outcome objects first
            outcome_list = []
            for outcome_row in outcomes:
                outcome = Outcome(
                    id=outcome_row[0],
                    market_id=outcome_row[1],
                    name=outcome_row[2],
                    clob_token_id=outcome_row[3],
                    price=outcome_row[4],
                )
                outcome_list.append(outcome)
            
            # Create Market object with outcomes
            market = Market(
                id=market_id,
                slug=result[1] or "",
                question=result[2] or "",
                description="",
                category=result[5],
                status=MarketStatus(result[6]) if result[6] else MarketStatus.OPEN,
                end_date=result[7],
                liquidity=result[3],
                volume_24h=result[4],
                outcomes=outcome_list,
            )
        
        print(f"Testing strategy on market: {market.question[:50]}...")
        
        # Create strategy context
        context = StrategyContext(
            account_equity=Decimal("10000"),
            available_capital=Decimal("10000"),
            current_positions={},
            max_position_size=Decimal("1000"),
            max_portfolio_exposure=Decimal("0.25"),
            timestamp=datetime.now(timezone.utc),
        )
        
        # Get market data
        market_data = engine._get_market_data(market)
        
        if market_data is None or (market_data.ohlcv is None or len(market_data.ohlcv) == 0):
            print("⚠ No market data available for strategy execution")
            print("  → Cannot generate signals without OHLCV data")
            return False
        
        # Create and run strategy
        strategy = TimeDecayStrategy(config={
            "min_signal_strength": 0.5,
            "min_time_to_close_hours": 0.5,
        })
        
        print(f"\nExecuting {strategy.name}...")
        
        try:
            result = strategy.analyze(market, market_data, context)
            
            print(f"\n✓ Strategy executed successfully:")
            print(f"  Signals: {len(result.signals)}")
            print(f"  Confidence: {result.confidence:.2f}")
            print(f"  Latency: {result.execution_latency_ms:.2f}ms" if result.execution_latency_ms else "  Latency: N/A")
            
            if result.signals:
                for signal in result.signals[:3]:
                    print(f"\n  Signal:")
                    print(f"    Direction: {signal.direction}")
                    print(f"    Strength: {signal.strength:.3f}")
                    print(f"    Target price: {signal.target_price}")
            else:
                print("\n  No signals generated (market may not meet strategy criteria)")
            
            return True
            
        except Exception as strategy_error:
            print(f"✗ Strategy execution failed: {strategy_error}")
            import traceback
            traceback.print_exc()
            return False
        
    except Exception as e:
        print(f"✗ Single strategy test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_batch_signal_generation():
    """Test batch signal generation on multiple markets."""
    print("\n" + "=" * 60)
    print("5. BATCH SIGNAL GENERATION TEST")
    print("=" * 60)
    
    try:
        import asyncio
        from polytrader.signals.polymarket.signal_engine import SignalEngine
        from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
        from polytrader.signals.polymarket.strategies.time_decay_strategy import TimeDecayStrategy
        from polytrader.core.models_polymarket import Market, MarketStatus, Outcome
        from sqlalchemy import text
        
        db = get_database()
        engine = SignalEngine(database=db, persist_results=False)
        
        # Find multiple markets with OHLCV data
        markets = []
        with db.session() as session:
            results = session.execute(text("""
                SELECT DISTINCT m.id, m.slug, m.question, m.liquidity, m.volume_24h,
                       m.category, m.status, m.end_date
                FROM markets m
                JOIN ohlcv_bars o ON m.id = o.market_id
                WHERE m.status = 'open'
                AND m.liquidity > 500
                ORDER BY m.volume_24h DESC NULLS LAST
                LIMIT 10
            """)).fetchall()
            
            for result in results:
                outcomes = session.execute(text("""
                    SELECT id, market_id, name, clob_token_id, price
                    FROM outcomes
                    WHERE market_id = :market_id
                """), {"market_id": result[0]}).fetchall()
                
                # Create Outcome objects first
                outcome_list = []
                for outcome_row in outcomes:
                    outcome = Outcome(
                        id=outcome_row[0],
                        market_id=outcome_row[1],
                        name=outcome_row[2],
                        clob_token_id=outcome_row[3],
                        price=outcome_row[4],
                    )
                    outcome_list.append(outcome)
                
                # Create Market object with outcomes
                market = Market(
                    id=result[0],
                    slug=result[1] or "",
                    question=result[2] or "",
                    description="",
                    category=result[5],
                    status=MarketStatus(result[6]) if result[6] else MarketStatus.OPEN,
                    end_date=result[7],
                    liquidity=result[3],
                    volume_24h=result[4],
                    outcomes=outcome_list,
                )
                
                markets.append(market)
        
        if len(markets) == 0:
            print("⚠ No markets with OHLCV data found for batch test")
            return False
        
        print(f"Testing batch signal generation on {len(markets)} markets")
        
        # Create strategies
        strategies = [
            TimeDecayStrategy(config={"min_signal_strength": 0.5}),
        ]
        
        # Create context
        context = StrategyContext(
            account_equity=Decimal("10000"),
            available_capital=Decimal("10000"),
            current_positions={},
            max_position_size=Decimal("1000"),
            max_portfolio_exposure=Decimal("0.25"),
            timestamp=datetime.now(timezone.utc),
        )
        
        # Run batch generation
        print("\nRunning batch signal generation...")
        
        async def run_batch():
            return await engine.generate_signals(markets, strategies, context)
        
        results = asyncio.run(run_batch())
        
        total_signals = sum(len(r.signals) for r in results if r and r.signals)
        
        print(f"\n✓ Batch signal generation completed:")
        print(f"  Markets processed: {len(markets)}")
        print(f"  Strategy results: {len(results)}")
        print(f"  Total signals: {total_signals}")
        
        if total_signals == 0:
            print("\n⚠ No signals generated")
            print("  → Strategies may have strict criteria")
            print("  → Check market data freshness")
        
        return True
        
    except Exception as e:
        print(f"✗ Batch signal generation test FAILED: {e}")
        import traceback
        traceback.print_exc()
        return False


def main():
    """Run all signal engine tests."""
    print("\n" + "=" * 60)
    print("SIGNAL ENGINE COMPONENT TEST")
    print("=" * 60)
    
    results = {
        "Strategy Registration": test_strategy_registration(),
        "Engine Initialization": test_signal_engine_initialization(),
        "Market Data Loading": test_market_data_loading(),
        "Single Strategy": test_single_strategy_execution(),
        "Batch Generation": test_batch_signal_generation(),
    }
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for test_name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {test_name}: {status}")
        if not passed:
            all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("SIGNAL ENGINE: ALL TESTS PASSED")
    else:
        print("SIGNAL ENGINE: SOME TESTS FAILED")
        print("\nPotential Issues:")
        print("  - Strategy registration errors")
        print("  - Missing OHLCV data")
        print("  - Market data loading failures")
    print("=" * 60)
    
    return all_passed


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
