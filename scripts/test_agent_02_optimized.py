#!/usr/bin/env python3
"""
Test Agent 02 strategies with optimized parameters and mock data.

This script demonstrates signal generation with:
- Lower liquidity thresholds
- Mock sentiment data
- Mock orderbook data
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
from polytrader.core.models_polymarket import Market, Outcome, OrderbookSnapshot
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from sqlalchemy import func, desc

# Import strategies with optimized parameters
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
print("AGENT 02 - OPTIMIZED TESTING WITH MOCK DATA")
print("=" * 70)

# Initialize strategies with ULTRA-LOW thresholds for testing
strategies = [
    ("Sentiment Divergence", SentimentDivergenceStrategy(
        divergence_threshold=0.10,  # Much lower from 0.2
        min_confidence=0.5,  # Lower from 0.6
        min_liquidity=Decimal("100"),  # Very low for testing
    )),
    ("Contrarian Reversal", ContrarianStrategy(
        extreme_threshold_high=0.75,  # Lower from 0.80
        extreme_threshold_low=0.25,  # Higher from 0.20
        require_rsi_confirmation=False,  # More permissive
        min_liquidity=Decimal("100"),
    )),
    ("Sentiment Mean Reversion", SentimentMeanReversionStrategy(
        min_z_score=0.3,  # Much lower from 0.5
        std_multiplier=1.0,  # Very narrow bands from 1.5
        lookback_period=5,  # Very short lookback from 10
        require_sentiment_alignment=False,  # More permissive for testing
        min_liquidity=Decimal("100"),
    )),
    ("Volatility-Sentiment", VolatilitySentimentStrategy(
        min_vol_divergence=0.10,  # Much lower from 0.2
        spread_threshold_tight=0.05,  # Much looser from 0.03
        min_liquidity=Decimal("100"),
    )),
]

print(f"\nInitialized {len(strategies)} strategies with optimized parameters:")
for name, strategy in strategies:
    print(f"  ✅ {name} ({strategy.name} v{strategy.version})")

# Mock sentiment data generator
def generate_mock_sentiment(price):
    """Generate mock sentiment based on price."""
    if price > 0.7:
        # High price - generate bearish divergence (contrarian opportunity)
        return {
            "sentiment_divergence": {
                "divergence": -0.35,  # Whales selling, retail buying
                "confidence": 0.75,
                "whale_flow": -8000,
                "retail_flow": 5000,
                "total_volume": 13000,
                "whale_count": 4,
                "retail_count": 15,
            },
            "external_sentiment": -0.4,  # Bearish news
        }
    elif price < 0.3:
        # Low price - generate bullish divergence
        return {
            "sentiment_divergence": {
                "divergence": 0.40,  # Whales buying, retail selling
                "confidence": 0.80,
                "whale_flow": 10000,
                "retail_flow": -6000,
                "total_volume": 16000,
                "whale_count": 6,
                "retail_count": 18,
            },
            "external_sentiment": 0.5,  # Bullish news
        }
    else:
        # Mid price - neutral sentiment
        return {
            "sentiment_divergence": {
                "divergence": 0.15,
                "confidence": 0.65,
                "whale_flow": 3000,
                "retail_flow": 1000,
                "total_volume": 4000,
                "whale_count": 3,
                "retail_count": 12,
            },
            "external_sentiment": 0.1,
        }

# Mock orderbook generator
def generate_mock_orderbook(market_id, outcome_id, price):
    """Generate mock orderbook based on price."""
    spread = 0.02 + (abs(price - 0.5) * 0.06)  # Wider spread away from 50%
    
    # Imbalance based on price (more bids if low, more asks if high)
    if price < 0.4:
        imbalance = 2.5  # Buy pressure
        bid_depth = Decimal("3000")
        ask_depth = Decimal("1200")
    elif price > 0.6:
        imbalance = 0.4  # Sell pressure
        bid_depth = Decimal("1000")
        ask_depth = Decimal("2500")
    else:
        imbalance = 1.0  # Balanced
        bid_depth = Decimal("2000")
        ask_depth = Decimal("2000")
    
    return OrderbookSnapshot(
        market_id=market_id,
        outcome_id=outcome_id,
        timestamp=datetime.utcnow(),
        best_bid_price=Decimal(str(price - spread/2)),
        best_bid_size=bid_depth / Decimal("3"),
        best_ask_price=Decimal(str(price + spread/2)),
        best_ask_size=ask_depth / Decimal("3"),
        midpoint=Decimal(str(price)),
        spread=Decimal(str(spread)),
        bid_depth=bid_depth,
        ask_depth=ask_depth,
        imbalance_ratio=imbalance,
    )

# Connect to database
db = get_database()

with db.session() as session:
    # Find markets
    print("\n" + "-" * 70)
    print("LOADING TEST MARKETS")
    print("-" * 70)
    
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
    
    print(f"\nLoaded {len(market_bar_counts)} markets with OHLCV data")
    
    # Test strategies
    print("\n" + "-" * 70)
    print("GENERATING SIGNALS")
    print("-" * 70)
    
    strategy_stats = {name: {"tested": 0, "signals": 0} for name, _ in strategies}
    all_signals = []
    
    for market_id, bar_count in market_bar_counts:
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
            liquidity=market_model.liquidity or Decimal("2000"),  # Assume $2k
            volume_24h=market_model.volume_24h or Decimal("5000"),
            volume_total=market_model.volume_total or Decimal("10000"),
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
        
        # Load OHLCV
        bars = (
            session.query(OHLCVBarModel)
            .filter(OHLCVBarModel.market_id == market_id)
            .order_by(OHLCVBarModel.timestamp)
            .all()
        )
        
        if len(bars) < 20:
            continue
        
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
        
        # Get current price
        current_price = float(outcomes[0].price) if outcomes else 0.5
        
        # Generate mock data
        mock_sentiment = generate_mock_sentiment(current_price)
        mock_orderbook = generate_mock_orderbook(market.id, outcomes[0].id, current_price)
        
        # Create MarketData with mocks
        market_data = MarketData(
            market=market,
            all_outcomes=outcomes,
            ohlcv=ohlcv_data,
            orderbook=mock_orderbook,
            external_data=mock_sentiment,
        )
        
        # Create context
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
        
        print(f"\nMarket: {market.question[:50]}...")
        print(f"  Price: ${current_price:.3f} | Bars: {len(bars)} | Liquidity: ${float(market.liquidity):,.0f}")
        print(f"  Sentiment: divergence={mock_sentiment['sentiment_divergence']['divergence']:.2f}, external={mock_sentiment['external_sentiment']:.2f}")
        print(f"  Orderbook: spread={float(mock_orderbook.spread):.3f}, imbalance={mock_orderbook.imbalance_ratio:.2f}")
        
        # Test each strategy
        for strategy_name, strategy in strategies:
            strategy_stats[strategy_name]["tested"] += 1
            
            try:
                result = strategy.analyze(market, market_data, context)
                
                if result.signals:
                    strategy_stats[strategy_name]["signals"] += len(result.signals)
                    print(f"  ✅ {strategy_name}: {len(result.signals)} signal(s), confidence={result.confidence:.2f}")
                    for signal in result.signals:
                        print(f"     → {signal.direction.value} strength={signal.strength:.2f}")
                        all_signals.append((strategy_name, signal, result.confidence))
                else:
                    reason = result.market_conditions.get("reason", "no_signal")
                    print(f"  ⚪ {strategy_name}: No signal ({reason})")
            
            except Exception as e:
                print(f"  ❌ {strategy_name}: Error - {str(e)}")
    
    # Summary
    print("\n" + "=" * 70)
    print("TESTING SUMMARY")
    print("=" * 70)
    
    for strategy_name, stats in strategy_stats.items():
        print(f"\n{strategy_name}:")
        print(f"  Markets Tested: {stats['tested']}")
        print(f"  Signals Generated: {stats['signals']}")
        if stats['tested'] > 0:
            signal_rate = (stats['signals'] / stats['tested']) * 100
            print(f"  Signal Rate: {signal_rate:.1f}%")
    
    total_signals = sum(s['signals'] for s in strategy_stats.values())
    
    print("\n" + "-" * 70)
    print(f"Total Signals Generated: {total_signals}")
    
    if total_signals > 0:
        print("\nTop Signals:")
        sorted_signals = sorted(all_signals, key=lambda x: x[2], reverse=True)[:5]
        for i, (strat, sig, conf) in enumerate(sorted_signals, 1):
            print(f"  {i}. {strat}: {sig.direction.value} (confidence={conf:.2f})")
    
    print("\n" + "=" * 70)
    if total_signals >= 5:
        print("✅ SUCCESS - STRATEGIES GENERATING SIGNALS!")
    elif total_signals > 0:
        print("⚠️  PARTIAL SUCCESS - SOME SIGNALS GENERATED")
    else:
        print("❌ NO SIGNALS - FURTHER OPTIMIZATION NEEDED")
    print("=" * 70)
    print()
