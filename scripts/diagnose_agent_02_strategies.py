#!/usr/bin/env python3
"""
Comprehensive Diagnostic Script for Agent 02 (Sentiment Trader) Strategies

Investigates why Agent 2 strategies aren't generating signals despite:
- Very permissive thresholds (0.5% edge, 10% confidence, $500 liquidity)
- 33,566 open markets available

Tests all Agent 2 strategies:
1. sentiment_divergence
2. contrarian_reversal
3. sentiment_mean_reversion
4. volatility_sentiment

Usage:
    python scripts/diagnose_agent_02_strategies.py [--strategy STRATEGY_NAME] [--markets N] [--permissive]
"""

import sys
import argparse
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from typing import Dict, Any, Optional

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
from sqlalchemy import func, and_
import pandas as pd

setup_logging()
logger = get_logger(__name__)


# Agent 2 strategy names
AGENT_02_STRATEGIES = [
    "sentiment_divergence",
    "contrarian_reversal",
    "sentiment_mean_reversion",
    "volatility_sentiment",
]


class DiagnosticResult:
    """Tracks diagnostic information for a market/strategy pair."""
    
    def __init__(self, market_id: str, market_question: str, strategy_name: str):
        self.market_id = market_id
        self.market_question = market_question
        self.strategy_name = strategy_name
        self.data_available = False
        self.outcomes_count = 0
        self.ohlcv_bars_count = 0
        self.liquidity = None
        self.primary_outcome_price = None
        self.blocking_reason = None
        self.blocking_metadata = {}
        self.signal_generated = False
        self.confidence = None
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for reporting."""
        return {
            "market_id": self.market_id[:20] + "..." if len(self.market_id) > 20 else self.market_id,
            "question": self.market_question[:60] + "..." if len(self.market_question) > 60 else self.market_question,
            "strategy": self.strategy_name,
            "data_available": self.data_available,
            "outcomes": self.outcomes_count,
            "ohlcv_bars": self.ohlcv_bars_count,
            "liquidity": float(self.liquidity) if self.liquidity else None,
            "price": self.primary_outcome_price,
            "blocking_reason": self.blocking_reason,
            "blocking_metadata": self.blocking_metadata,
            "signal_generated": self.signal_generated,
            "confidence": self.confidence,
        }


def diagnose_strategy(
    strategy_name: str,
    market_limit: int = 20,
    permissive_mode: bool = False,
) -> None:
    """Diagnose a single Agent 2 strategy."""
    
    print("=" * 80)
    print(f"DIAGNOSTIC: {strategy_name} (Agent 02)")
    print("=" * 80)
    print(f"Mode: {'PERMISSIVE (lowered thresholds)' if permissive_mode else 'STANDARD'}")
    print(f"Time: {datetime.utcnow().isoformat()}Z\n")
    
    # Get strategy from registry
    registry = get_default_registry()
    try:
        if permissive_mode:
            # Create with permissive thresholds
            strategy = _create_strategy_permissive(strategy_name)
        else:
            strategy = registry.create_instance(strategy_name)
    except Exception as e:
        print(f"❌ Failed to create strategy: {e}")
        logger.error("strategy_creation_failed", strategy_name=strategy_name, error=str(e), exc_info=True)
        return
    
    # Print strategy thresholds
    print("📊 STRATEGY THRESHOLDS:")
    print("-" * 80)
    _print_strategy_thresholds(strategy, strategy_name)
    print()
    
    # Get database
    database = get_database()
    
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
        
        # Get open markets with data, ordered by liquidity
        markets = (
            session.query(MarketModel)
            .join(markets_with_data, MarketModel.id == markets_with_data.c.market_id)
            .filter(MarketModel.status == "open")
            .order_by(MarketModel.liquidity.desc().nullslast())
            .limit(market_limit)
            .all()
        )
        
        print(f"📈 TESTING {len(markets)} MARKETS")
        print("-" * 80)
        print()
        
        results = []
        blocking_reasons = {}
        
        for i, market in enumerate(markets, 1):
            result = DiagnosticResult(market.id, market.question, strategy_name)
            results.append(result)
            
            print(f"Market {i}/{len(markets)}: {market.question[:70]}")
            print(f"  ID: {market.id[:20]}...")
            print(f"  Liquidity: ${float(market.liquidity) if market.liquidity else 0:,.2f}")
            
            try:
                # 1. Check data availability
                outcomes = session.query(OutcomeModel).filter(
                    OutcomeModel.market_id == market.id
                ).all()
                
                bars = session.query(OHLCVBarModel).filter(
                    OHLCVBarModel.market_id == market.id
                ).order_by(OHLCVBarModel.timestamp).all()
                
                result.outcomes_count = len(outcomes)
                result.ohlcv_bars_count = len(bars)
                result.liquidity = market.liquidity
                
                print(f"  Data: {len(outcomes)} outcomes, {len(bars)} OHLCV bars")
                
                # Blocking Check 1: No outcomes
                if not outcomes or len(outcomes) == 0:
                    result.blocking_reason = "no_outcomes"
                    blocking_reasons["no_outcomes"] = blocking_reasons.get("no_outcomes", 0) + 1
                    print(f"  ❌ BLOCKED: No outcomes")
                    print()
                    continue
                
                result.data_available = True
                
                # 2. Build MarketData
                ohlcv_data = [{
                    "timestamp": bar.timestamp,
                    "open": float(bar.open),
                    "high": float(bar.high),
                    "low": float(bar.low),
                    "close": float(bar.close),
                    "volume": float(bar.volume) if bar.volume else 0,
                } for bar in bars]
                ohlcv_df = pd.DataFrame(ohlcv_data) if ohlcv_data else None
                
                # Determine market type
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
                
                # Get primary outcome price
                primary_outcome = core_outcomes[0]
                current_price = float(primary_outcome.price)
                result.primary_outcome_price = current_price
                
                print(f"  Primary Outcome Price: {current_price:.4f}")
                
                # Blocking Check 2: Invalid price
                if current_price <= 0 or current_price >= 1:
                    result.blocking_reason = "invalid_price"
                    blocking_reasons["invalid_price"] = blocking_reasons.get("invalid_price", 0) + 1
                    print(f"  ❌ BLOCKED: Invalid price ({current_price:.4f})")
                    print()
                    continue
                
                # Build MarketData with minimal external data (sentiment strategies may need this)
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                    external_data={},  # Empty for now - sentiment data may not be available
                    orderbook=None,  # May not be available
                )
                
                # 3. Create context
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
                
                # 4. Run strategy analysis with detailed error handling
                try:
                    strategy_result = strategy.analyze(core_market, market_data, context)
                    
                    if strategy_result and strategy_result.signals:
                        result.signal_generated = True
                        result.confidence = strategy_result.confidence
                        print(f"  ✅✅✅ SIGNAL GENERATED! ({len(strategy_result.signals)} signals)")
                        print(f"     Confidence: {strategy_result.confidence:.3f}")
                        for sig in strategy_result.signals:
                            print(f"     - {sig.direction.value} @ {sig.strength:.3f} strength")
                    else:
                        # Try to extract blocking reason from result
                        if strategy_result:
                            if hasattr(strategy_result, 'market_conditions') and strategy_result.market_conditions:
                                blocking_key = list(strategy_result.market_conditions.keys())[0] if strategy_result.market_conditions else None
                                if blocking_key:
                                    result.blocking_reason = blocking_key
                                    result.blocking_metadata = strategy_result.market_conditions
                                    blocking_reasons[blocking_key] = blocking_reasons.get(blocking_key, 0) + 1
                                    print(f"  ❌ No signals generated")
                                    print(f"     Blocking reason: {blocking_key}")
                                    if strategy_result.metadata:
                                        print(f"     Metadata: {strategy_result.metadata}")
                                else:
                                    result.blocking_reason = "unknown"
                                    print(f"  ❌ No signals generated (unknown reason)")
                            else:
                                result.blocking_reason = "no_signals"
                                print(f"  ❌ No signals generated")
                        else:
                            result.blocking_reason = "strategy_returned_none"
                            print(f"  ❌ Strategy returned None")
                
                except Exception as e:
                    result.blocking_reason = f"strategy_error: {str(e)[:100]}"
                    blocking_reasons["strategy_error"] = blocking_reasons.get("strategy_error", 0) + 1
                    print(f"  ❌ ERROR in strategy.analyze(): {e}")
                    logger.error("strategy_analysis_failed", market_id=market.id, strategy=strategy_name, error=str(e), exc_info=True)
            
            except Exception as e:
                result.blocking_reason = f"processing_error: {str(e)[:100]}"
                blocking_reasons["processing_error"] = blocking_reasons.get("processing_error", 0) + 1
                print(f"  ❌ Error processing market: {e}")
                logger.error("market_processing_failed", market_id=market.id, error=str(e), exc_info=True)
            
            print()
        
        # Summary
        print("=" * 80)
        print("DIAGNOSTIC SUMMARY")
        print("=" * 80)
        print(f"Strategy: {strategy_name}")
        print(f"Total Markets Tested: {len(results)}")
        print(f"Markets with Data: {sum(1 for r in results if r.data_available)}")
        print(f"Signals Generated: {sum(1 for r in results if r.signal_generated)}")
        print()
        print("Blocking Reasons:")
        for reason, count in sorted(blocking_reasons.items(), key=lambda x: -x[1]):
            print(f"  {reason}: {count} markets")
        print()
        
        # Detailed breakdown
        if blocking_reasons:
            print("=" * 80)
            print("DETAILED BREAKDOWN")
            print("=" * 80)
            
            # Group by blocking reason
            by_reason = {}
            for result in results:
                reason = result.blocking_reason or "passed_all_checks"
                if reason not in by_reason:
                    by_reason[reason] = []
                by_reason[reason].append(result)
            
            for reason, group in sorted(by_reason.items(), key=lambda x: -len(x[1])):
                print(f"\n{reason.upper().replace('_', ' ')}: {len(group)} markets")
                for r in group[:5]:  # Show first 5
                    print(f"  - {r.market_question[:60]}")
                    if r.blocking_metadata:
                        print(f"    Metadata: {r.blocking_metadata}")
        
        print()


def _create_strategy_permissive(strategy_name: str):
    """Create strategy with permissive thresholds."""
    from polytrader.signals.polymarket.strategies.sentiment_divergence_strategy import SentimentDivergenceStrategy
    from polytrader.signals.polymarket.strategies.contrarian_strategy import ContrarianStrategy
    from polytrader.signals.polymarket.strategies.sentiment_mean_reversion_strategy import SentimentMeanReversionStrategy
    from polytrader.signals.polymarket.strategies.volatility_sentiment_strategy import VolatilitySentimentStrategy
    
    if strategy_name == "sentiment_divergence":
        return SentimentDivergenceStrategy(
            divergence_threshold=0.1,  # 10% instead of 30%
            min_confidence=0.1,  # 10% instead of 70%
            min_liquidity=Decimal("500"),  # $500 instead of $5000
        )
    elif strategy_name == "contrarian_reversal":
        return ContrarianStrategy(
            extreme_threshold_high=0.7,  # 70% instead of 80%
            extreme_threshold_low=0.3,  # 30% instead of 20%
            rsi_overbought=65,  # Lower threshold
            rsi_oversold=35,  # Higher threshold
            require_rsi_confirmation=False,  # Don't require RSI
            min_liquidity=Decimal("500"),
            lookback_bars=10,  # Lower requirement
        )
    elif strategy_name == "sentiment_mean_reversion":
        return SentimentMeanReversionStrategy(
            min_liquidity=Decimal("500"),
            # Add other permissive params if available
        )
    elif strategy_name == "volatility_sentiment":
        return VolatilitySentimentStrategy(
            min_liquidity=Decimal("500"),
            # Add other permissive params if available
        )
    else:
        raise ValueError(f"Unknown strategy: {strategy_name}")


def _print_strategy_thresholds(strategy, strategy_name: str):
    """Print strategy thresholds."""
    threshold_info = []
    
    # Common thresholds
    if hasattr(strategy, 'min_liquidity'):
        threshold_info.append(f"  Min Liquidity: ${strategy.min_liquidity:,.0f}")
    if hasattr(strategy, 'min_confidence'):
        threshold_info.append(f"  Min Confidence: {strategy.min_confidence:.3f}")
    if hasattr(strategy, 'divergence_threshold'):
        threshold_info.append(f"  Divergence Threshold: {strategy.divergence_threshold:.3f}")
    if hasattr(strategy, 'extreme_threshold_high'):
        threshold_info.append(f"  Extreme High: {strategy.extreme_threshold_high:.3f}")
    if hasattr(strategy, 'extreme_threshold_low'):
        threshold_info.append(f"  Extreme Low: {strategy.extreme_threshold_low:.3f}")
    if hasattr(strategy, 'rsi_overbought'):
        threshold_info.append(f"  RSI Overbought: {strategy.rsi_overbought:.1f}")
    if hasattr(strategy, 'rsi_oversold'):
        threshold_info.append(f"  RSI Oversold: {strategy.rsi_oversold:.1f}")
    if hasattr(strategy, 'lookback_bars'):
        threshold_info.append(f"  Lookback Bars: {strategy.lookback_bars}")
    
    if threshold_info:
        for info in threshold_info:
            print(info)
    else:
        print("  (No standard thresholds found - check strategy implementation)")


def main():
    parser = argparse.ArgumentParser(description='Diagnose Agent 02 strategies')
    parser.add_argument('--strategy', type=str, choices=AGENT_02_STRATEGIES, help='Strategy name to test (default: test all)')
    parser.add_argument('--markets', type=int, default=20, help='Number of markets to test (default: 20)')
    parser.add_argument('--permissive', action='store_true', help='Use permissive thresholds (0.5% edge, 10% confidence, $500 liquidity)')
    
    args = parser.parse_args()
    
    if args.strategy:
        diagnose_strategy(args.strategy, args.markets, args.permissive)
    else:
        # Test all Agent 2 strategies
        print("Testing all Agent 02 strategies...\n")
        for strategy_name in AGENT_02_STRATEGIES:
            diagnose_strategy(strategy_name, args.markets, args.permissive)
            print("\n" + "=" * 80 + "\n")


if __name__ == "__main__":
    main()
