#!/usr/bin/env python3
"""
Simple backtest for Value Hunter strategies with real data.

This script:
1. Loads a market with OHLCV data from database
2. Runs both Value Hunter strategies
3. Reports signals and basic metrics
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from datetime import datetime, timedelta
from decimal import Decimal
from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.models import OHLCVBarModel, MarketModel, OutcomeModel
from sqlalchemy import func, desc

setup_logging()
logger = get_logger(__name__)

print("\n" + "=" * 70)
print("VALUE HUNTER - SIMPLE BACKTEST WITH REAL DATA")
print("=" * 70)

db = get_database()

with db.session() as session:
    # Find markets with most OHLCV bars
    print("\n1. Finding markets with OHLCV data...")
    
    market_bar_counts = (
        session.query(
            OHLCVBarModel.market_id,
            func.count(OHLCVBarModel.id).label('bar_count')
        )
        .group_by(OHLCVBarModel.market_id)
        .order_by(desc('bar_count'))
        .limit(5)
        .all()
    )
    
    print(f"   Found {len(market_bar_counts)} markets with data:")
    for market_id, count in market_bar_counts:
        print(f"   - {market_id[:12]}...: {count} bars")
    
    if not market_bar_counts:
        print("\n❌ No OHLCV data found. Run data collection first.")
        sys.exit(1)
    
    # Use the market with most bars
    best_market_id, bar_count = market_bar_counts[0]
    print(f"\n2. Using market {best_market_id[:12]}... ({bar_count} bars)")
    
    # Load market
    market = session.query(MarketModel).filter(MarketModel.id == best_market_id).first()
    if not market:
        print(f"❌ Market not found: {best_market_id}")
        sys.exit(1)
    
    print(f"   Question: {market.question[:60]}...")
    print(f"   Volume: ${float(market.volume_total):,.0f}")
    
    # Load outcomes
    outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id == best_market_id).all()
    print(f"   Outcomes: {len(outcomes)}")
    for outcome in outcomes[:3]:
        print(f"   - {outcome.name}: ${float(outcome.price):.3f}")
    
    # Load OHLCV bars
    bars = (
        session.query(OHLCVBarModel)
        .filter(OHLCVBarModel.market_id == best_market_id)
        .order_by(OHLCVBarModel.timestamp)
        .all()
    )
    
    print(f"\n3. Loaded {len(bars)} OHLCV bars")
    if bars:
        print(f"   Earliest: {bars[0].timestamp}")
        print(f"   Latest: {bars[-1].timestamp}")
        print(f"   Timeframe: {bars[0].timeframe}")
    
    # Convert to pandas DataFrame
    import pandas as pd
    
    ohlcv_data = []
    for bar in bars:
        ohlcv_data.append({
            "timestamp": bar.timestamp,
            "open": float(bar.open),
            "high": float(bar.high),
            "low": float(bar.low),
            "close": float(bar.close),
            "volume": float(bar.volume),
        })
    
    ohlcv_df = pd.DataFrame(ohlcv_data)
    
    # Import strategies
    from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
    from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
    from polytrader.signals.polymarket.strategies.market_data import MarketData
    from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
    
    # Convert to core models
    from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
    
    core_market = Market(
        id=market.id,
        slug=market.slug,
        question=market.question,
        description=market.description,
        category=market.category,
        status=MarketStatus(market.status),
        market_type=MarketType(market.market_type),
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
    
    # Create market data
    market_data = MarketData(
        market=core_market,
        all_outcomes=core_outcomes,
        ohlcv=ohlcv_df,
    )
    
    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        current_positions={},
        risk_limits={},
        market_conditions={},
    )
    
    # Test Value-Based Market Selection
    print("\n4. Testing Value-Based Market Selection Strategy")
    vbms = ValueBasedMarketSelection(
        margin_of_safety=0.2,
        min_edge_threshold=0.05,
    )
    
    result_vbms = vbms.analyze(core_market, market_data, context)
    
    print(f"   Signals: {len(result_vbms.signals)}")
    print(f"   Confidence: {result_vbms.confidence:.2f}")
    
    if result_vbms.signals:
        for i, signal in enumerate(result_vbms.signals, 1):
            print(f"\n   Signal {i}:")
            print(f"   - Direction: {signal.direction.value}")
            print(f"   - Strength: {signal.strength:.2f}")
            print(f"   - Outcome: {signal.outcome_id[:12]}...")
    else:
        print("   No signals generated")
    
    if result_vbms.metadata:
        print(f"\n   Metadata:")
        for key, value in list(result_vbms.metadata.items())[:5]:
            print(f"   - {key}: {value}")
    
    # Test Clear Win Detection
    print("\n5. Testing Clear Win Detection Strategy")
    cwd = ClearWinDetection(
        max_margin=0.15,
        min_probability=0.75,
    )
    
    result_cwd = cwd.analyze(core_market, market_data, context)
    
    print(f"   Signals: {len(result_cwd.signals)}")
    print(f"   Confidence: {result_cwd.confidence:.2f}")
    
    if result_cwd.signals:
        for i, signal in enumerate(result_cwd.signals, 1):
            print(f"\n   Signal {i}:")
            print(f"   - Direction: {signal.direction.value}")
            print(f"   - Strength: {signal.strength:.2f}")
            print(f"   - Outcome: {signal.outcome_id[:12]}...")
    else:
        print("   No signals generated")
    
    if result_cwd.metadata:
        print(f"\n   Metadata:")
        for key, value in list(result_cwd.metadata.items())[:5]:
            print(f"   - {key}: {value}")

print("\n" + "=" * 70)
print("BACKTEST COMPLETE")
print("=" * 70)

total_signals = len(result_vbms.signals) + len(result_cwd.signals)
print(f"\nTotal Signals Generated: {total_signals}")
print(f"VBMS: {len(result_vbms.signals)} signals, confidence: {result_vbms.confidence:.2f}")
print(f"CWD: {len(result_cwd.signals)} signals, confidence: {result_cwd.confidence:.2f}")

if total_signals > 0:
    print("\n✅ Strategies are generating signals on real data!")
else:
    print("\n⚠️  No signals generated.")
    print("   This is normal if:")
    print("   - Market prices are fairly valued")
    print("   - Not enough edge detected")
    print("   - Risk thresholds not met")

print("\n" + "=" * 70 + "\n")
