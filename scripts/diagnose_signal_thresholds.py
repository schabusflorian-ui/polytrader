#!/usr/bin/env python3
"""
Diagnostic script to check why no signals are being generated.

This will:
1. Show actual market conditions vs thresholds
2. Find "near miss" markets that almost triggered signals
3. Show liquidity distribution
4. Show edge calculations
5. Identify the bottleneck preventing signals
"""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
from sqlalchemy import func
from polytrader.data.storage import get_database
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.clear_win_detection import ClearWinDetection
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext

db = get_database()

print("=" * 80)
print("SIGNAL THRESHOLD DIAGNOSTIC")
print("=" * 80)
print()

# Check liquidity distribution
print("📊 LIQUIDITY DISTRIBUTION")
print("-" * 80)

with db.session() as session:
    markets = session.query(
        MarketModel.liquidity
    ).filter(
        MarketModel.status == "open",
        MarketModel.liquidity.isnot(None)
    ).all()
    
    liquidity_values = [float(m.liquidity) for m in markets if m.liquidity]
    
    if liquidity_values:
        liq_df = pd.DataFrame(liquidity_values, columns=["liquidity"])
        
        print(f"Total open markets with liquidity: {len(liquidity_values):,}")
        print(f"\nPercentiles:")
        print(f"  10th: ${liq_df['liquidity'].quantile(0.10):,.2f}")
        print(f"  25th: ${liq_df['liquidity'].quantile(0.25):,.2f}")
        print(f"  50th (median): ${liq_df['liquidity'].quantile(0.50):,.2f}")
        print(f"  75th: ${liq_df['liquidity'].quantile(0.75):,.2f}")
        print(f"  90th: ${liq_df['liquidity'].quantile(0.90):,.2f}")
        print(f"\nMean: ${liq_df['liquidity'].mean():,.2f}")
        print(f"Max: ${liq_df['liquidity'].max():,.2f}")
        
        # Check how many meet the $10k threshold
        above_10k = len([l for l in liquidity_values if l >= 10000])
        above_1k = len([l for l in liquidity_values if l >= 1000])
        above_500 = len([l for l in liquidity_values if l >= 500])
        
        print(f"\n⚠️  CRITICAL THRESHOLD ANALYSIS:")
        print(f"  Markets with liquidity >= $10,000: {above_10k:,} ({above_10k/len(liquidity_values)*100:.1f}%)")
        print(f"  Markets with liquidity >= $1,000:  {above_1k:,} ({above_1k/len(liquidity_values)*100:.1f}%)")
        print(f"  Markets with liquidity >= $500:    {above_500:,} ({above_500/len(liquidity_values)*100:.1f}%)")
        
        if above_10k < len(liquidity_values) * 0.2:
            print(f"\n  🚨 PROBLEM DETECTED: Only {above_10k/len(liquidity_values)*100:.1f}% of markets meet $10k liquidity!")

print()
print("=" * 80)
print("🎯 STRATEGY THRESHOLDS (CURRENT)")
print("-" * 80)

strategy = ValueBasedMarketSelection(
    margin_of_safety=0.2,
    min_edge_threshold=0.05,
    min_confidence=0.70,
)

print(f"Value-Based Market Selection:")
print(f"  Min Edge: {strategy.min_edge_threshold * 100}%")
print(f"  Min Confidence: {strategy.min_confidence * 100}%")
print(f"  Margin of Safety: {strategy.margin_of_safety * 100}%")
print(f"  Min Liquidity: ${strategy.min_liquidity:,}")
print()
print(f"💡 For a signal to trigger, ALL these must be true:")
print(f"  1. Market liquidity >= ${strategy.min_liquidity:,}")
print(f"  2. Probability confidence >= {strategy.min_confidence * 100}%")
print(f"  3. Edge >= {strategy.min_edge_threshold * 100}%")
print(f"  4. Price < (estimated_prob * {1 - strategy.margin_of_safety})")
print(f"     e.g., if estimated_prob=0.50, price must be < 0.40")

print()
print("=" * 80)
print("🔍 ANALYZING SAMPLE MARKETS (Top 20 by liquidity)")
print("-" * 80)

with db.session() as session:
    # Get top markets by liquidity with enough data
    markets_with_data = (
        session.query(
            OHLCVBarModel.market_id,
            func.count(OHLCVBarModel.id).label('bar_count')
        )
        .group_by(OHLCVBarModel.market_id)
        .having(func.count(OHLCVBarModel.id) >= 30)
        .subquery()
    )
    
    top_markets = (
        session.query(MarketModel)
        .join(markets_with_data, MarketModel.id == markets_with_data.c.market_id)
        .filter(MarketModel.status == "open")
        .order_by(MarketModel.liquidity.desc().nullslast())
        .limit(20)
        .all()
    )
    
    print(f"\nFound {len(top_markets)} markets to analyze\n")
    
    near_misses = []
    
    for i, market in enumerate(top_markets, 1):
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
        
        # Analyze with strategy
        result = strategy.analyze(core_market, market_data, context)
        
        # Get estimated probability if we can
        current_price = float(outcomes[0].price)
        estimated_prob, prob_confidence = strategy._estimate_true_probability(market_data, current_price)
        
        # Calculate what would trigger a signal
        edge = estimated_prob - current_price
        edge_pct = (edge / current_price * 100) if current_price > 0 else 0
        safety_threshold = estimated_prob * (1.0 - strategy.margin_of_safety)
        
        # Check each condition
        passes_liquidity = market.liquidity and market.liquidity >= strategy.min_liquidity
        passes_confidence = prob_confidence >= strategy.min_confidence
        passes_edge = edge >= strategy.min_edge_threshold
        passes_safety = current_price < safety_threshold
        
        failed_checks = []
        if not passes_liquidity:
            failed_checks.append(f"liquidity ${float(market.liquidity) if market.liquidity else 0:,.0f} < $10,000")
        if not passes_confidence:
            failed_checks.append(f"confidence {prob_confidence:.2f} < 0.70")
        if not passes_edge:
            failed_checks.append(f"edge {edge:.3f} ({edge_pct:.1f}%) < 0.05 (5%)")
        if not passes_safety:
            failed_checks.append(f"price {current_price:.3f} >= safety threshold {safety_threshold:.3f}")
        
        # Store near misses (failing only 1-2 checks)
        if len(failed_checks) <= 2 and len(failed_checks) > 0:
            near_misses.append({
                "market": market,
                "question": market.question[:60],
                "liquidity": float(market.liquidity) if market.liquidity else 0,
                "price": current_price,
                "estimated_prob": estimated_prob,
                "confidence": prob_confidence,
                "edge": edge,
                "edge_pct": edge_pct,
                "failed_checks": failed_checks,
                "checks_passed": 4 - len(failed_checks),
            })
        
        # Print first 5 in detail
        if i <= 5:
            print(f"{i}. {market.question[:60]}...")
            print(f"   Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.0f}")
            print(f"   Price: {current_price:.3f} | Est. Prob: {estimated_prob:.3f} | Edge: {edge:.3f} ({edge_pct:+.1f}%)")
            print(f"   Confidence: {prob_confidence:.2f} | Safety Threshold: {safety_threshold:.3f}")
            print(f"   Checks: Liq={passes_liquidity} Conf={passes_confidence} Edge={passes_edge} Safety={passes_safety}")
            if len(result.signals) > 0:
                print(f"   ✅ SIGNAL GENERATED!")
            else:
                print(f"   ❌ Failed: {', '.join(failed_checks)}")
            print()

print()
print("=" * 80)
print("🎯 NEAR MISSES (Markets that almost triggered signals)")
print("-" * 80)

if near_misses:
    near_misses.sort(key=lambda x: x["checks_passed"], reverse=True)
    
    print(f"\nFound {len(near_misses)} markets that passed 2-3 out of 4 checks:\n")
    
    for i, nm in enumerate(near_misses[:10], 1):
        print(f"{i}. {nm['question']}...")
        print(f"   ✅ Passed {nm['checks_passed']}/4 checks")
        print(f"   ❌ Failed: {', '.join(nm['failed_checks'])}")
        print(f"   📊 Liq: ${nm['liquidity']:,.0f} | Price: {nm['price']:.3f} | Edge: {nm['edge_pct']:+.1f}% | Conf: {nm['confidence']:.2f}")
        print()
else:
    print("\n❌ No near misses found. Markets are failing 3+ checks.")
    print("   This suggests thresholds may be too conservative.")

print()
print("=" * 80)
print("💡 RECOMMENDATIONS")
print("-" * 80)

# Calculate bottleneck
with db.session() as session:
    total_with_data = (
        session.query(func.count(func.distinct(OHLCVBarModel.market_id)))
        .filter(
            OHLCVBarModel.market_id.in_(
                session.query(OHLCVBarModel.market_id)
                .group_by(OHLCVBarModel.market_id)
                .having(func.count(OHLCVBarModel.id) >= 30)
            )
        )
        .scalar()
    )
    
    open_markets = (
        session.query(func.count(MarketModel.id))
        .filter(MarketModel.status == "open")
        .scalar()
    )
    
    high_liq_markets = (
        session.query(func.count(MarketModel.id))
        .filter(
            MarketModel.status == "open",
            MarketModel.liquidity >= 10000
        )
        .scalar()
    )

print(f"\nData Funnel:")
print(f"  Total open markets: {open_markets:,}")
print(f"  Markets with 30+ bars: {total_with_data:,}")
print(f"  Markets with liquidity >= $10k: {high_liq_markets:,}")
print()

if high_liq_markets < total_with_data * 0.2:
    print("🚨 PRIMARY BOTTLENECK: Min Liquidity ($10,000)")
    print()
    print("   The $10,000 liquidity threshold is filtering out most markets.")
    print("   Options:")
    print("   1. Lower to $1,000 (would include more markets)")
    print("   2. Lower to $500 (aggressive, but more opportunities)")
    print("   3. Keep at $10k (conservative, wait for high-quality opportunities)")
    print()
    print("   Recommendation: Test with $1,000 to validate the pipeline,")
    print("   then increase back to $10k for production.")

if len(near_misses) == 0:
    print("\n⚠️  SECONDARY ISSUE: Multiple checks failing")
    print()
    print("   Even markets that pass liquidity are failing other checks.")
    print("   This suggests:")
    print("   1. Markets are generally efficient (good!)")
    print("   2. Need more historical data for confidence")
    print("   3. Thresholds may be too conservative")

print()
print("=" * 80)
