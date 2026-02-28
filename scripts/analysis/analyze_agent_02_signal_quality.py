#!/usr/bin/env python3
"""
Analyze Signal Quality for Agent 02 Strategies

Compares signal quality metrics before and after fixes to ensure
we haven't compromised edge by making strategies more permissive.

Metrics analyzed:
- Signal confidence distribution
- Signal strength distribution
- Z-score distribution (for mean reversion)
- Divergence magnitude (for sentiment divergence)
- Data source quality (real vs fallback)
"""

import sys
import argparse
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
from typing import Dict, List, Any
from collections import defaultdict

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.auto_register import get_default_registry
from sqlalchemy import func
import pandas as pd
import numpy as np

setup_logging()
logger = get_logger(__name__)


def analyze_signal_quality(
    strategy_name: str,
    market_limit: int = 50,
    permissive_mode: bool = False,
) -> Dict[str, Any]:
    """Analyze signal quality for a strategy."""
    
    print("=" * 80)
    print(f"SIGNAL QUALITY ANALYSIS: {strategy_name}")
    print("=" * 80)
    print(f"Mode: {'PERMISSIVE' if permissive_mode else 'STANDARD'}")
    print(f"Time: {datetime.now(timezone.utc).isoformat()}Z\n")
    
    # Get strategy
    registry = get_default_registry()
    try:
        if permissive_mode:
            # Create with permissive thresholds
            from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import SentimentDivergenceStrategy
            from polytrader.signals.polymarket.strategies.contrarian_strategy import ContrarianStrategy
            from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_strategy import SentimentMeanReversionStrategy
            from polytrader.signals.polymarket.strategies.volatility_sentiment_strategy import VolatilitySentimentStrategy
            
            if strategy_name == "sentiment_divergence":
                strategy = SentimentDivergenceStrategy(
                    divergence_threshold=0.1,
                    min_confidence=0.1,
                    min_liquidity=Decimal("500"),
                )
            elif strategy_name == "contrarian_reversal":
                strategy = ContrarianStrategy(
                    extreme_threshold_high=0.7,
                    extreme_threshold_low=0.3,
                    rsi_overbought=65,
                    rsi_oversold=35,
                    require_rsi_confirmation=False,
                    min_liquidity=Decimal("500"),
                    lookback_bars=10,
                )
            elif strategy_name == "sentiment_mean_reversion":
                strategy = SentimentMeanReversionStrategy(
                    std_multiplier=1.5,
                    min_z_score=1.0,
                    require_sentiment_alignment=False,
                    min_liquidity=Decimal("500"),
                )
            elif strategy_name == "volatility_sentiment":
                strategy = VolatilitySentimentStrategy(
                    min_liquidity=Decimal("500"),
                )
            else:
                strategy = registry.create_instance(strategy_name)
        else:
            strategy = registry.create_instance(strategy_name)
    except Exception as e:
        print(f"❌ Failed to create strategy: {e}")
        return {}
    
    # Get database
    database = get_database()
    
    signals = []
    blocking_reasons = defaultdict(int)
    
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
        
        markets = (
            session.query(MarketModel)
            .join(markets_with_data, MarketModel.id == markets_with_data.c.market_id)
            .filter(MarketModel.status == "open")
            .order_by(MarketModel.liquidity.desc().nullslast())
            .limit(market_limit)
            .all()
        )
        
        print(f"📈 Testing {len(markets)} markets...\n")
        
        for market in markets:
            try:
                # Get data
                outcomes = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == market.id
                ).all()
                
                bars = session.query(OHLCVBarModel).filter(
                    OHLCVBarModel.market_id == market.id
                ).order_by(OHLCVBarModel.timestamp).all()
                
                if not outcomes or len(bars) < 10:
                    continue
                
                # Build MarketData
                ohlcv_data = [{
                    "timestamp": bar.timestamp,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume) if bar.volume else 0,
                } for bar in bars]
                ohlcv_df = pd.DataFrame(ohlcv_data) if ohlcv_data else None
                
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
                
                primary_outcome = core_outcomes[0]
                current_price = float(primary_outcome.price)
                
                if current_price <= 0 or current_price >= 1:
                    blocking_reasons["invalid_price"] += 1
                    continue
                
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                    external_data={},
                    orderbook=None,
                )
                
                context = StrategyContext(
                    account_equity=Decimal("10000"),
                    current_positions={},
                    risk_limits=RiskLimits(
                        max_position_size=Decimal("1000"),
                        max_category_exposure=Decimal("5000"),
                        risk_per_trade=Decimal("0.02"),
                        max_drawdown=Decimal("0.20"),
                    ),
                    market_conditions=None,
                    available_capital=Decimal("10000"),
                )
                
                # Run strategy
                try:
                    result = strategy.analyze(core_market, market_data, context)
                    
                    if result and result.signals:
                        for signal in result.signals:
                            signal_data = {
                                "strategy": strategy_name,
                                "market_id": market.id,
                                "direction": signal.direction.value,
                                "strength": signal.strength,
                                "confidence": result.confidence,
                                "metadata": signal.metadata,
                                "market_conditions": result.market_conditions,
                            }
                            
                            # Extract quality metrics from metadata
                            if "z_score" in signal.metadata:
                                signal_data["z_score"] = float(signal.metadata.get("z_score", 0))
                            if "divergence" in signal.metadata:
                                signal_data["divergence"] = float(signal.metadata.get("divergence", 0))
                            if "source" in signal.metadata:
                                signal_data["data_source"] = signal.metadata.get("source", "unknown")
                            
                            signals.append(signal_data)
                    else:
                        if result and result.market_conditions:
                            reason = result.market_conditions.get("reason", "unknown")
                            blocking_reasons[reason] += 1
                
                except Exception as e:
                    blocking_reasons[f"error: {str(e)[:50]}"] += 1
            
            except Exception as e:
                blocking_reasons[f"processing_error"] += 1
                continue
    
    # Analyze quality
    if not signals:
        print("❌ No signals generated - cannot analyze quality")
        return {}
    
    print(f"✅ Generated {len(signals)} signals\n")
    
    # Quality metrics
    confidences = [s["confidence"] for s in signals]
    strengths = [s["strength"] for s in signals]
    
    print("📊 SIGNAL QUALITY METRICS")
    print("-" * 80)
    print(f"Total Signals: {len(signals)}")
    print(f"\nConfidence Distribution:")
    print(f"  Mean: {np.mean(confidences):.3f}")
    print(f"  Median: {np.median(confidences):.3f}")
    print(f"  Min: {np.min(confidences):.3f}")
    print(f"  Max: {np.max(confidences):.3f}")
    print(f"  Std Dev: {np.std(confidences):.3f}")
    print(f"  Signals with confidence ≥ 0.6: {sum(1 for c in confidences if c >= 0.6)} ({sum(1 for c in confidences if c >= 0.6)/len(confidences)*100:.1f}%)")
    print(f"  Signals with confidence ≥ 0.7: {sum(1 for c in confidences if c >= 0.7)} ({sum(1 for c in confidences if c >= 0.7)/len(confidences)*100:.1f}%)")
    
    print(f"\nStrength Distribution:")
    print(f"  Mean: {np.mean(strengths):.3f}")
    print(f"  Median: {np.median(strengths):.3f}")
    print(f"  Min: {np.min(strengths):.3f}")
    print(f"  Max: {np.max(strengths):.3f}")
    print(f"  Signals with strength ≥ 0.5: {sum(1 for s in strengths if s >= 0.5)} ({sum(1 for s in strengths if s >= 0.5)/len(strengths)*100:.1f}%)")
    
    # Strategy-specific metrics
    if strategy_name == "sentiment_mean_reversion":
        z_scores = [s.get("z_score", 0) for s in signals if "z_score" in s]
        if z_scores:
            print(f"\nZ-Score Distribution (Mean Reversion):")
            print(f"  Mean: {np.mean(z_scores):.3f}")
            print(f"  Median: {np.median(z_scores):.3f}")
            print(f"  Min: {np.min(z_scores):.3f}")
            print(f"  Max: {np.max(z_scores):.3f}")
            print(f"  Signals with |Z| ≥ 1.0: {sum(1 for z in z_scores if abs(z) >= 1.0)} ({sum(1 for z in z_scores if abs(z) >= 1.0)/len(z_scores)*100:.1f}%)")
            print(f"  Signals with |Z| ≥ 1.5: {sum(1 for z in z_scores if abs(z) >= 1.5)} ({sum(1 for z in z_scores if abs(z) >= 1.5)/len(z_scores)*100:.1f}%)")
    
    if strategy_name == "sentiment_divergence":
        divergences = [abs(s.get("divergence", 0)) for s in signals if "divergence" in s]
        data_sources = [s.get("data_source", "unknown") for s in signals]
        if divergences:
            print(f"\nDivergence Magnitude Distribution:")
            print(f"  Mean: {np.mean(divergences):.3f}")
            print(f"  Median: {np.median(divergences):.3f}")
            print(f"  Min: {np.min(divergences):.3f}")
            print(f"  Max: {np.max(divergences):.3f}")
            print(f"  Signals with divergence ≥ 0.3: {sum(1 for d in divergences if d >= 0.3)} ({sum(1 for d in divergences if d >= 0.3)/len(divergences)*100:.1f}%)")
        
        if data_sources:
            source_counts = defaultdict(int)
            for source in data_sources:
                source_counts[source] += 1
            print(f"\nData Source Quality:")
            for source, count in source_counts.items():
                print(f"  {source}: {count} signals ({count/len(signals)*100:.1f}%)")
    
    # Quality assessment
    print(f"\n📈 QUALITY ASSESSMENT")
    print("-" * 80)
    
    high_quality = sum(1 for s in signals if s["confidence"] >= 0.6 and s["strength"] >= 0.4)
    medium_quality = sum(1 for s in signals if s["confidence"] >= 0.5 and s["strength"] >= 0.3)
    low_quality = len(signals) - medium_quality
    
    print(f"High Quality (conf ≥ 0.6, strength ≥ 0.4): {high_quality} ({high_quality/len(signals)*100:.1f}%)")
    print(f"Medium Quality (conf ≥ 0.5, strength ≥ 0.3): {medium_quality} ({medium_quality/len(signals)*100:.1f}%)")
    print(f"Low Quality: {low_quality} ({low_quality/len(signals)*100:.1f}%)")
    
    # Recommendations
    print(f"\n💡 RECOMMENDATIONS")
    print("-" * 80)
    
    avg_confidence = np.mean(confidences)
    avg_strength = np.mean(strengths)
    
    if avg_confidence < 0.5:
        print("⚠️  WARNING: Average confidence is low (< 0.5)")
        print("   Consider tightening thresholds or requiring better data")
    elif avg_confidence < 0.6:
        print("ℹ️  Average confidence is moderate (0.5-0.6)")
        print("   Signals are acceptable but could be improved with better data")
    else:
        print("✅ Average confidence is good (≥ 0.6)")
    
    if avg_strength < 0.4:
        print("⚠️  WARNING: Average strength is low (< 0.4)")
        print("   Signals may be weak - consider raising thresholds")
    elif avg_strength < 0.5:
        print("ℹ️  Average strength is moderate (0.4-0.5)")
        print("   Signals are acceptable")
    else:
        print("✅ Average strength is good (≥ 0.5)")
    
    if low_quality > len(signals) * 0.2:
        print(f"⚠️  WARNING: {low_quality} low-quality signals ({low_quality/len(signals)*100:.1f}%)")
        print("   Consider tightening quality filters")
    else:
        print(f"✅ Low-quality signals are minimal ({low_quality/len(signals)*100:.1f}%)")
    
    print()
    
    return {
        "total_signals": len(signals),
        "avg_confidence": float(np.mean(confidences)),
        "avg_strength": float(np.mean(strengths)),
        "high_quality_pct": high_quality / len(signals) * 100,
        "low_quality_pct": low_quality / len(signals) * 100,
        "blocking_reasons": dict(blocking_reasons),
    }


def main():
    parser = argparse.ArgumentParser(description='Analyze Agent 02 signal quality')
    parser.add_argument('--strategy', type=str, help='Strategy name (default: all Agent 02)')
    parser.add_argument('--markets', type=int, default=50, help='Number of markets to test')
    parser.add_argument('--permissive', action='store_true', help='Use permissive thresholds')
    
    args = parser.parse_args()
    
    strategies = ["sentiment_divergence", "contrarian_reversal", "sentiment_mean_reversion", "volatility_sentiment"]
    
    if args.strategy:
        strategies = [args.strategy]
    
    results = {}
    for strategy_name in strategies:
        result = analyze_signal_quality(strategy_name, args.markets, args.permissive)
        results[strategy_name] = result
        print("\n" + "=" * 80 + "\n")
    
    # Summary
    print("=" * 80)
    print("OVERALL QUALITY SUMMARY")
    print("=" * 80)
    
    for strategy_name, result in results.items():
        if result:
            print(f"\n{strategy_name}:")
            print(f"  Signals: {result['total_signals']}")
            print(f"  Avg Confidence: {result['avg_confidence']:.3f}")
            print(f"  Avg Strength: {result['avg_strength']:.3f}")
            print(f"  High Quality: {result['high_quality_pct']:.1f}%")
            print(f"  Low Quality: {result['low_quality_pct']:.1f}%")


if __name__ == "__main__":
    main()
