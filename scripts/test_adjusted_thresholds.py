#!/usr/bin/env python3
"""Test if adjusted thresholds would generate signals."""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from sqlalchemy import func, desc

db = get_database()

print("=" * 80)
print("TESTING ADJUSTED THRESHOLDS")
print("=" * 80)
print()

# Create strategy with ADJUSTED thresholds
strategy = ValueBasedMarketSelection(
    margin_of_safety=0.2,
    min_edge_threshold=0.05,
    min_confidence=0.70,
    min_liquidity=Decimal("1000"),  # ← ADJUSTED from 10,000 to 1,000
)

print(f"Strategy Configuration:")
print(f"  Min Liquidity: ${strategy.min_liquidity:,}")
print(f"  Min Edge: {strategy.min_edge_threshold * 100}%")
print(f"  Min Confidence: {strategy.min_confidence * 100}%")
print(f"  Margin of Safety: {strategy.margin_of_safety * 100}%")
print()

# Test on top 50 markets by liquidity >= $1k
with db.session() as session:
    markets_with_data = (
        session.query(
            OHLCVBarModel.market_id,
            func.count(OHLCVBarModel.id).label('bar_count')
        )
        .group_by(OHLCVBarModel.market_id)
        .having(func.count(OHLCVBarModel.id) >= 30)
        .subquery()
    )
    
    test_markets = (
        session.query(MarketModel)
        .join(markets_with_data, MarketModel.id == markets_with_data.c.market_id)
        .filter(
            MarketModel.status == "open",
            MarketModel.liquidity >= 1000  # Only test markets >= $1k
        )
        .order_by(MarketModel.liquidity.desc())
        .limit(50)
        .all()
    )
    
    print(f"Testing {len(test_markets)} markets with liquidity >= $1,000")
    print("-" * 80)
    print()
    
    signals_found = 0
    
    for i, market in enumerate(test_markets, 1):
        # Get outcomes
        outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id == market.id).all()
        if not outcomes:
            continue
        
        # Get OHLCV
        bars = (
            session.query(OHLCVBarModel)
            .filter(OHLCVBarModel.market_id == market.id)
            .order_by(OHLCVBarModel.timestamp)
            .all()
        )
        
        if len(bars) < 30:
            continue
        
        # Create market data
        ohlcv_data = [{
            "timestamp": bar.timestamp,
            "close": float(bar.close),
        } for bar in bars]
        ohlcv_df = pd.DataFrame(ohlcv_data)
        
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
        
        market_data = MarketData(
            market=core_market,
            all_outcomes=core_outcomes,
            ohlcv=ohlcv_df,
        )
        
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits={},
            market_conditions={},
        )
        
        # Analyze
        result = strategy.analyze(core_market, market_data, context)
        
        if len(result.signals) > 0:
            signals_found += 1
            print(f"🎯 SIGNAL #{signals_found}")
            print(f"   Market: {market.question[:70]}...")
            print(f"   Liquidity: ${float(market.liquidity):,.2f}")
            print(f"   Confidence: {result.confidence:.2f}")
            print(f"   Metadata: {result.metadata}")
            print()
    
    print("=" * 80)
    print(f"RESULTS: {signals_found} signals found in {len(test_markets)} markets tested")
    print("=" * 80)
    
    if signals_found == 0:
        print()
        print("⚠️  Still no signals even with adjusted threshold!")
        print()
        print("Possible reasons:")
        print("  1. Confidence threshold (70%) is too high")
        print("  2. Edge threshold (5%) is too high") 
        print("  3. Margin of safety (20%) is too restrictive")
        print("  4. Markets are genuinely efficient (no mispricings)")
        print()
        print("Next step: Try even more relaxed thresholds for testing")
