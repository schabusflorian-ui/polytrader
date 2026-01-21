#!/usr/bin/env python3
"""Diagnose WHY markets are failing to generate signals."""

import sys
from pathlib import Path
from decimal import Decimal
from collections import Counter

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext
from sqlalchemy import func

db = get_database()

print("=" * 80)
print("COMPREHENSIVE FAILURE ANALYSIS")
print("=" * 80)
print()

# Test with $1k threshold
strategy = ValueBasedMarketSelection(
    margin_of_safety=0.2,
    min_edge_threshold=0.05,
    min_confidence=0.70,
    min_liquidity=Decimal("1000"),
)

print(f"Current Thresholds:")
print(f"  Min Liquidity: ${strategy.min_liquidity:,}")
print(f"  Min Edge: {strategy.min_edge_threshold:.1%}")
print(f"  Min Confidence: {strategy.min_confidence:.1%}")
print(f"  Margin of Safety: {strategy.margin_of_safety:.1%}")
print()

# Track failure reasons
failure_reasons = Counter()
all_failures = []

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
            MarketModel.liquidity >= 1000
        )
        .order_by(MarketModel.liquidity.desc())
        .limit(100)
        .all()
    )
    
    print(f"Analyzing {len(test_markets)} markets...")
    print("-" * 80)
    print()
    
    for market in test_markets:
        outcomes = session.query(OutcomeModel).filter(OutcomeModel.market_id == market.id).all()
        if not outcomes:
            failure_reasons["no_outcomes"] += 1
            continue
        
        bars = (
            session.query(OHLCVBarModel)
            .filter(OHLCVBarModel.market_id == market.id)
            .order_by(OHLCVBarModel.timestamp)
            .all()
        )
        
        if len(bars) < 30:
            failure_reasons["insufficient_bars"] += 1
            continue
        
        # Create objects
        ohlcv_data = [{"timestamp": bar.timestamp, "close": float(bar.close)} for bar in bars]
        ohlcv_df = pd.DataFrame(ohlcv_data)
        
        core_market = Market(
            id=market.id, slug=market.slug, question=market.question,
            description=market.description, category=market.category,
            status=MarketStatus(market.status), market_type=MarketType(market.market_type),
            end_date=market.end_date, volume_total=market.volume_total,
            volume_24h=market.volume_24h, liquidity=market.liquidity,
        )
        
        core_outcomes = [
            Outcome(id=o.id, market_id=o.market_id, name=o.name,
                   clob_token_id=o.clob_token_id, price=o.price)
            for o in outcomes
        ]
        
        market_data = MarketData(market=core_market, all_outcomes=core_outcomes, ohlcv=ohlcv_df)
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={}, risk_limits={}, market_conditions={},
        )
        
        # Analyze manually to see which check fails
        current_price = float(outcomes[0].price)
        
        # Check 1: Invalid price
        if current_price <= 0 or current_price >= 1:
            failure_reasons["invalid_price"] += 1
            continue
        
        # Check 2: Liquidity (should pass now)
        if not market.liquidity or market.liquidity < strategy.min_liquidity:
            failure_reasons["insufficient_liquidity"] += 1
            continue
        
        # Check 3: Probability estimation & confidence
        estimated_prob, prob_confidence = strategy._estimate_true_probability(market_data, current_price)
        
        if prob_confidence < strategy.min_confidence:
            failure_reasons["low_confidence"] += 1
            all_failures.append({
                "reason": "low_confidence",
                "market": market.question[:60],
                "liquidity": float(market.liquidity),
                "price": current_price,
                "estimated_prob": estimated_prob,
                "confidence": prob_confidence,
                "needed_confidence": strategy.min_confidence,
            })
            continue
        
        # Check 4: Edge
        edge = estimated_prob - current_price
        edge_pct = (edge / current_price * 100) if current_price > 0 else 0
        
        if edge < strategy.min_edge_threshold:
            failure_reasons["insufficient_edge"] += 1
            all_failures.append({
                "reason": "insufficient_edge",
                "market": market.question[:60],
                "liquidity": float(market.liquidity),
                "price": current_price,
                "estimated_prob": estimated_prob,
                "edge": edge,
                "edge_pct": edge_pct,
                "needed_edge": strategy.min_edge_threshold,
            })
            continue
        
        # Check 5: Margin of safety
        safety_threshold = estimated_prob * (1.0 - strategy.margin_of_safety)
        
        if current_price >= safety_threshold:
            failure_reasons["margin_of_safety_not_met"] += 1
            all_failures.append({
                "reason": "margin_of_safety",
                "market": market.question[:60],
                "liquidity": float(market.liquidity),
                "price": current_price,
                "estimated_prob": estimated_prob,
                "safety_threshold": safety_threshold,
                "needed": f"price < {safety_threshold:.3f}",
            })
            continue
        
        # If we get here, signal should trigger!
        print(f"🎯 WOULD GENERATE SIGNAL:")
        print(f"   {market.question[:70]}")
        print(f"   All checks passed!")
        print()

print()
print("=" * 80)
print("FAILURE ANALYSIS")
print("=" * 80)
print()

total = sum(failure_reasons.values())
print(f"Total markets analyzed: {total}")
print()
print("Failure breakdown:")
for reason, count in failure_reasons.most_common():
    pct = (count / total * 100) if total > 0 else 0
    print(f"  {reason:30s}: {count:4d} ({pct:5.1f}%)")

print()
print("=" * 80)
print("TOP 10 FAILURES BY CATEGORY")
print("=" * 80)

# Group by reason
by_reason = {}
for f in all_failures:
    reason = f["reason"]
    if reason not in by_reason:
        by_reason[reason] = []
    by_reason[reason].append(f)

for reason, failures in by_reason.items():
    print()
    print(f"\n{reason.upper().replace('_', ' ')} (showing first 5):")
    print("-" * 80)
    for i, f in enumerate(failures[:5], 1):
        print(f"\n{i}. {f['market']}...")
        for k, v in f.items():
            if k not in ["reason", "market"]:
                if isinstance(v, float):
                    print(f"   {k}: {v:.3f}")
                else:
                    print(f"   {k}: {v}")

print()
print("=" * 80)
print("RECOMMENDATION")
print("=" * 80)
print()

# Find the biggest bottleneck
if total > 0:
    biggest_bottleneck = failure_reasons.most_common(1)[0]
    reason, count = biggest_bottleneck
    pct = (count / total * 100)
    
    print(f"🚨 PRIMARY BOTTLENECK: {reason} ({pct:.1f}%)")
    print()
    
    if reason == "low_confidence":
        print("   The 70% confidence threshold is too high.")
        print("   Suggested fix: Lower to 50% or 60%")
        print()
        print("   Command:")
        print("   pkill -f monitor_signals_continuous")
        print("   python3 scripts/monitor_signals_continuous.py \\")
        print("     --interval 300 --min-bars 30 \\")
        print("     --min-liquidity 1000 --min-confidence 0.50 &")
    
    elif reason == "insufficient_edge":
        print("   The 5% edge threshold is too high.")
        print("   Suggested fix: Lower to 2% or 3%")
        print()
        print("   Command:")
        print("   pkill -f monitor_signals_continuous")
        print("   python3 scripts/monitor_signals_continuous.py \\")
        print("     --interval 300 --min-bars 30 \\")
        print("     --min-liquidity 1000 --min-edge 0.02 &")
    
    elif reason == "margin_of_safety":
        print("   The 20% margin of safety is too restrictive.")
        print("   This is hardcoded in the strategy and requires code change.")
        print("   Or combine with lower edge/confidence.")

print()
