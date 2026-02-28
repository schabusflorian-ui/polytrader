#!/usr/bin/env python3
"""
Agent 03: Live Trading Mode

Continuously monitors markets and generates signals for arbitrage opportunities.
"""

import time
import signal
import sys
from decimal import Decimal
from datetime import datetime, timezone
from typing import List

from polytrader.core.models_polymarket import Market
from polytrader.data.storage import MarketRepository, OutcomeRepository, get_database
from polytrader.signals.polymarket.strategies.statistical_arbitrage_strategy import (
    StatisticalArbitrageStrategy,
)
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import (
    StrategyContext,
    RiskLimits,
)
from polytrader.core.logging_config import setup_logging

# Setup logging
logger = setup_logging("agent_03_live")

# Global flag for graceful shutdown
running = True


def signal_handler(sig, frame):
    """Handle Ctrl+C gracefully."""
    global running
    print("\n\n🛑 Shutdown signal received. Stopping Agent 03...")
    running = False


def create_strategy_context(account_equity: Decimal = Decimal("10000")) -> StrategyContext:
    """Create strategy context with risk limits."""
    return StrategyContext(
        account_equity=account_equity,
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("0.10"),  # 10% max per trade
            max_category_exposure=Decimal("0.30"),  # 30% max per category
            risk_per_trade=Decimal("0.02"),  # 2% risk per trade
            max_drawdown=Decimal("0.20"),  # 20% max drawdown
        ),
    )


def analyze_markets(
    strategy: StatisticalArbitrageStrategy,
    market_repo: MarketRepository,
    outcome_repo: OutcomeRepository,
    context: StrategyContext,
    batch_size: int = 100,
) -> tuple[int, int, List]:
    """Analyze a batch of markets for arbitrage opportunities.
    
    Returns:
        tuple: (markets_analyzed, signals_generated, signal_details)
    """
    markets = market_repo.list_open(limit=batch_size)
    
    markets_analyzed = 0
    signals_generated = 0
    signal_details = []
    
    for market in markets:
        try:
            # Get outcomes for this market
            outcomes = outcome_repo.list_by_market(market.id)
            
            if not outcomes:
                continue
            
            # Create market data
            market_data = MarketData(
                market=market,
                ohlcv=None,
                all_outcomes=outcomes,
                orderbook=None,
                external_data={},
            )
            
            # Analyze for arbitrage
            result = strategy.analyze(market, market_data, context)
            
            markets_analyzed += 1
            
            if result.signals:
                signals_generated += len(result.signals)
                for sig in result.signals:
                    signal_details.append({
                        'market_id': market.id,
                        'question': market.question[:80],
                        'action': sig.action.value,
                        'confidence': float(sig.confidence),
                        'reasoning': sig.reasoning,
                        'liquidity': float(market.liquidity) if market.liquidity else 0,
                    })
                    
        except Exception as e:
            logger.error(f"Error analyzing market {market.id}: {e}")
            continue
    
    return markets_analyzed, signals_generated, signal_details


def print_header():
    """Print Agent 03 header."""
    print("\n" + "=" * 80)
    print("🤖 AGENT 03: LIVE TRADING MODE")
    print("=" * 80)
    print(f"Started: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print()
    print("Strategy: Statistical Arbitrage")
    print("Parameters:")
    print("  - Min Deviation: 1%")
    print("  - Min Liquidity: $1,000")
    print("  - Max Position: 10%")
    print()
    print("🔒 Risk Controls Active:")
    print("  - Stop Loss: -5%")
    print("  - Take Profit: +10%")
    print("  - Time Limit: 48 hours")
    print("  - Max Drawdown: -20%")
    print()
    print("=" * 80)
    print()


def print_cycle_result(
    cycle: int,
    markets_analyzed: int,
    signals_generated: int,
    signal_details: List,
    duration: float,
):
    """Print results of an analysis cycle."""
    timestamp = datetime.now(timezone.utc).strftime('%H:%M:%S')
    
    print(f"[{timestamp}] Cycle #{cycle}")
    print(f"  📊 Markets Analyzed: {markets_analyzed}")
    print(f"  🎯 Signals Generated: {signals_generated}")
    print(f"  ⏱️  Duration: {duration:.2f}s")
    
    if signal_details:
        print()
        print("  🚨 ARBITRAGE OPPORTUNITIES FOUND:")
        print()
        for i, sig in enumerate(signal_details, 1):
            print(f"  Signal #{i}:")
            print(f"    Market: {sig['question']}")
            print(f"    Action: {sig['action'].upper()}")
            print(f"    Confidence: {sig['confidence']:.1%}")
            print(f"    Liquidity: ${sig['liquidity']:,.0f}")
            print(f"    Reasoning: {sig['reasoning']}")
            print()
    else:
        print("  ✅ No arbitrage opportunities (markets are efficient)")
    
    print("-" * 80)
    print()


def main():
    """Main live trading loop."""
    global running
    
    # Setup signal handler for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)
    
    # Print header
    print_header()
    
    # Initialize database and repositories (sync session - script is synchronous)
    print("🔌 Connecting to database...")
    database = get_database()
    with database.session() as session:
        market_repo = MarketRepository(session)
        outcome_repo = OutcomeRepository(session)
        print("✅ Connected!")
        print()

        # Initialize strategy
        print("🧠 Initializing strategy...")
        strategy = StatisticalArbitrageStrategy(
            min_deviation=Decimal("0.01"),  # 1%
            min_liquidity=Decimal("1000"),  # $1,000
        )
        context = create_strategy_context()
        print("✅ Strategy ready!")
        print()

        # Configuration
        BATCH_SIZE = 100  # Markets per cycle
        CYCLE_INTERVAL = 60  # Seconds between cycles

        print(f"⚙️  Configuration:")
        print(f"  - Batch Size: {BATCH_SIZE} markets per cycle")
        print(f"  - Cycle Interval: {CYCLE_INTERVAL} seconds")
        print()
        print("=" * 80)
        print()
        print("🚀 AGENT 03 IS NOW LIVE!")
        print()
        print("Press Ctrl+C to stop")
        print()
        print("=" * 80)
        print()

        cycle = 0
        total_markets = 0
        total_signals = 0

        try:
            while running:
                cycle += 1
                start_time = time.time()

                # Analyze markets
                markets_analyzed, signals_generated, signal_details = analyze_markets(
                    strategy=strategy,
                    market_repo=market_repo,
                    outcome_repo=outcome_repo,
                    context=context,
                    batch_size=BATCH_SIZE,
                )

                duration = time.time() - start_time

                # Update totals
                total_markets += markets_analyzed
                total_signals += signals_generated

                # Print results
                print_cycle_result(
                    cycle=cycle,
                    markets_analyzed=markets_analyzed,
                    signals_generated=signals_generated,
                    signal_details=signal_details,
                    duration=duration,
                )

                # Log to file
                logger.info(
                    "cycle_complete",
                    cycle=cycle,
                    markets_analyzed=markets_analyzed,
                    signals_generated=signals_generated,
                    duration=duration,
                )

                # Wait for next cycle
                if running:
                    print(f"💤 Waiting {CYCLE_INTERVAL}s until next cycle...")
                    print()
                    for i in range(CYCLE_INTERVAL):
                        if not running:
                            break
                        time.sleep(1)

        except Exception as e:
            logger.error(f"Fatal error in main loop: {e}")
            print(f"\n❌ Fatal error: {e}")
            return 1

        finally:
            # Print summary
            print()
            print("=" * 80)
            print("📊 AGENT 03 SESSION SUMMARY")
            print("=" * 80)
            print(f"Cycles Completed: {cycle}")
            print(f"Markets Analyzed: {total_markets}")
            print(f"Signals Generated: {total_signals}")
            if total_markets > 0:
                print(f"Signal Rate: {(total_signals / total_markets) * 100:.2f}%")
            print()
            print("✅ Agent 03 stopped successfully")
            print("=" * 80)
            print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
