#!/usr/bin/env python3
"""
Test Agent 02 (Sentiment Trader) strategies with real data.

This script:
1. Loads markets with OHLCV data from database
2. Tests each strategy individually
3. Reports signals and performance metrics
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from datetime import datetime, timedelta
from decimal import Decimal
import pandas as pd

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel, OutcomeModel
from polytrader.core.models_polymarket import Market, Outcome
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from sqlalchemy import func, desc

# Import strategies
from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import (
    SentimentDivergenceStrategy,
)
from polytrader.signals.polymarket.strategies.contrarian_strategy import (
    ContrarianStrategy,
)
from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_strategy import (
    SentimentMeanReversionStrategy,
)
from polytrader.signals.polymarket.strategies.volatility_sentiment_strategy import (
    VolatilitySentimentStrategy,
)

setup_logging()
logger = get_logger(__name__)

print("\n" + "=" * 70)
print("AGENT 02 (SENTIMENT TRADER) - STRATEGY TESTING")
print("=" * 70)

# Initialize strategies
strategies = [
    ("Sentiment Divergence", SentimentDivergenceStrategy()),
    ("Contrarian Reversal", ContrarianStrategy()),
    ("Sentiment Mean Reversion", SentimentMeanReversionStrategy()),
    ("Volatility-Sentiment", VolatilitySentimentStrategy()),
]

print(f"\nInitialized {len(strategies)} strategies:")
for name, strategy in strategies:
    print(f"  ✅ {name} ({strategy.name} v{strategy.version})")

# Connect to database
db = get_database()

with db.session() as session:
    # Find markets with most OHLCV bars
    print("\n" + "-" * 70)
    print("FINDING TEST MARKETS")
    print("-" * 70)
    
    market_bar_counts = (
        session.query(
            OHLCVBarModel.market_id,
            func.count(OHLCVBarModel.id).label('bar_count')
        )
        .group_by(OHLCVBarModel.market_id)
        .order_by(desc('bar_count'))
        .limit(10)
        .all()
    )
    
    print(f"\nFound {len(market_bar_counts)} markets with OHLCV data:")
    for i, (market_id, count) in enumerate(market_bar_counts[:5], 1):
        print(f"  {i}. {market_id[:12]}...: {count} bars")
    
    if not market_bar_counts:
        print("\n❌ No OHLCV data found. Run data collection first.")
        sys.exit(1)
    
    # Test strategies on multiple markets
    print("\n" + "-" * 70)
    print("TESTING STRATEGIES")
    print("-" * 70)
    
    strategy_stats = {name: {"tested": 0, "signals": 0, "errors": 0} for name, _ in strategies}
    
    for market_id, bar_count in market_bar_counts[:5]:  # Test on top 5 markets
        # Load market
        market_model = session.query(MarketModel).filter(MarketModel.id == market_id).first()
        if not market_model:
            continue
        
        # Load outcomes
        outcome_models = session.query(OutcomeModel).filter(
            OutcomeModel.market_id == market_id
        ).all()
        
        if not outcome_models:
            continue
        
        # Convert to domain models
        market = Market(
            id=market_model.id,
            question=market_model.question,
            category=market_model.category or "unknown",
            liquidity=market_model.liquidity or Decimal("0"),
            volume_24h=market_model.volume_24h or Decimal("0"),
            volume_total=market_model.volume_total or Decimal("0"),
            start_date=market_model.start_date,
            end_date=market_model.end_date,
        )
        
        outcomes = [
            Outcome(
                id=o.id,
                market_id=o.market_id,
                name=o.name,
                price=o.price or Decimal("0.5"),
            )
            for o in outcome_models
        ]
        
        # Load OHLCV bars
        bars = (
            session.query(OHLCVBarModel)
            .filter(OHLCVBarModel.market_id == market_id)
            .order_by(OHLCVBarModel.timestamp)
            .all()
        )
        
        if len(bars) < 20:  # Need minimum data
            continue
        
        # Convert bars to DataFrame
        ohlcv_data = pd.DataFrame([
            {
                "timestamp": bar.timestamp,
                "open": float(bar.open),
                "high": float(bar.high),
                "low": float(bar.low),
                "close": float(bar.close),
                "volume": float(bar.volume),
            }
            for bar in bars
        ])
        ohlcv_data.set_index("timestamp", inplace=True)
        
        # Create MarketData
        market_data = MarketData(
            market=market,
            all_outcomes=outcomes,
            ohlcv=ohlcv_data,
            orderbook=None,  # Not available in this test
            indicators=None,
            external_data=None,  # Sentiment data not available in simple test
        )
        
        # Create StrategyContext
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits=RiskLimits(
                max_position_size=Decimal("1000"),
                max_category_exposure=Decimal("5000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
            available_capital=Decimal("10000"),
        )
        
        print(f"\nTesting market: {market.question[:50]}...")
        print(f"  Data: {len(bars)} bars, {len(outcomes)} outcomes")
        
        # Test each strategy
        for strategy_name, strategy in strategies:
            strategy_stats[strategy_name]["tested"] += 1
            
            try:
                result = strategy.analyze(market, market_data, context)
                
                if result.signals:
                    strategy_stats[strategy_name]["signals"] += len(result.signals)
                    print(f"  ✅ {strategy_name}: {len(result.signals)} signal(s), confidence={result.confidence:.2f}")
                    for signal in result.signals:
                        print(f"     → {signal.direction.value} {outcomes[0].name[:30]}...")
                else:
                    reason = result.market_conditions.get("reason", "no_signal")
                    print(f"  ⚪ {strategy_name}: No signal ({reason})")
            
            except Exception as e:
                strategy_stats[strategy_name]["errors"] += 1
                print(f"  ❌ {strategy_name}: Error - {str(e)[:50]}...")
    
    # Summary
    print("\n" + "=" * 70)
    print("TESTING SUMMARY")
    print("=" * 70)
    
    for strategy_name, stats in strategy_stats.items():
        print(f"\n{strategy_name}:")
        print(f"  Markets Tested: {stats['tested']}")
        print(f"  Signals Generated: {stats['signals']}")
        print(f"  Errors: {stats['errors']}")
        if stats['tested'] > 0:
            signal_rate = (stats['signals'] / stats['tested']) * 100
            print(f"  Signal Rate: {signal_rate:.1f}%")
    
    total_tested = sum(s['tested'] for s in strategy_stats.values())
    total_signals = sum(s['signals'] for s in strategy_stats.values())
    total_errors = sum(s['errors'] for s in strategy_stats.values())
    
    print("\n" + "-" * 70)
    print(f"Total Markets Tested: {total_tested}")
    print(f"Total Signals Generated: {total_signals}")
    print(f"Total Errors: {total_errors}")
    print(f"Overall Success Rate: {((total_tested - total_errors) / total_tested * 100):.1f}%")
    
    print("\n" + "=" * 70)
    if total_errors == 0:
        print("✅ ALL TESTS PASSED - NO ERRORS")
    else:
        print(f"⚠️  TESTS COMPLETED WITH {total_errors} ERROR(S)")
    print("=" * 70)
    print()
