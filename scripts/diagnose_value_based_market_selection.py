#!/usr/bin/env python3
"""
Diagnostic Script for Value-Based Market Selection Strategy

Investigates why the strategy isn't generating signals despite:
- Very permissive thresholds (0.5% edge, 10% confidence, $500 liquidity)
- 33,566 open markets available

Tests the strategy with verbose logging showing:
- Data availability per market
- Each blocking condition check
- Threshold comparisons (actual vs required)
- Edge calculations step-by-step
- Exact filtering point for each market

Usage:
    python scripts/diagnose_value_based_market_selection.py [--markets N] [--permissive]
"""

import sys
import argparse
from pathlib import Path
from decimal import Decimal
from datetime import datetime
from typing import Dict, Any

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository, OutcomeRepository, OHLCVBarRepository
from polytrader.data.storage.models import MarketModel, OutcomeModel, OHLCVBarModel
from polytrader.core.models_polymarket import Market, Outcome, MarketStatus, MarketType
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from sqlalchemy import func, and_
import pandas as pd

setup_logging()
logger = get_logger(__name__)


class DiagnosticResult:
    """Tracks diagnostic information for a market."""
    
    def __init__(self, market_id: str, market_question: str):
        self.market_id = market_id
        self.market_question = market_question
        self.data_available = False
        self.outcomes_count = 0
        self.ohlcv_bars_count = 0
        self.liquidity = None
        self.primary_outcome_price = None
        self.blocking_reason = None
        self.estimated_prob = None
        self.prob_confidence = None
        self.edge_calc = None
        self.margin_of_safety_check = None
        self.signal_generated = False
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for reporting."""
        return {
            "market_id": self.market_id[:20] + "...",
            "question": self.market_question[:60] + "..." if len(self.market_question) > 60 else self.market_question,
            "data_available": self.data_available,
            "outcomes": self.outcomes_count,
            "ohlcv_bars": self.ohlcv_bars_count,
            "liquidity": float(self.liquidity) if self.liquidity else None,
            "price": self.primary_outcome_price,
            "blocking_reason": self.blocking_reason,
            "estimated_prob": self.estimated_prob,
            "prob_confidence": self.prob_confidence,
            "edge_pct": float(self.edge_calc.edge_percentage) if self.edge_calc else None,
            "is_value_bet": self.edge_calc.is_value_bet if self.edge_calc else None,
            "margin_of_safety_met": self.margin_of_safety_check,
            "signal_generated": self.signal_generated,
        }


def diagnose_strategy(
    market_limit: int = 20,
    permissive_mode: bool = False,
) -> None:
    """Diagnose why value_based_market_selection isn't generating signals."""
    
    print("=" * 80)
    print("DIAGNOSTIC: value_based_market_selection")
    print("=" * 80)
    print(f"Mode: {'PERMISSIVE (lowered thresholds)' if permissive_mode else 'STANDARD'}")
    print(f"Time: {datetime.utcnow().isoformat()}Z\n")
    
    # Initialize strategy with permissive thresholds if requested
    if permissive_mode:
        strategy = ValueBasedMarketSelection(
            margin_of_safety=0.05,  # 5% instead of 20%
            min_edge_threshold=0.005,  # 0.5% instead of 5%
            min_confidence=0.1,  # 10% instead of 70%
            min_liquidity=Decimal("500"),  # $500 instead of $10,000
            use_config_thresholds=False,  # Override config
        )
        print("📊 PERMISSIVE THRESHOLDS:")
        print(f"  Margin of Safety: 5% (standard: 20%)")
        print(f"  Min Edge: 0.5% (standard: 5%)")
        print(f"  Min Confidence: 10% (standard: 70%)")
        print(f"  Min Liquidity: $500 (standard: $10,000)")
    else:
        strategy = ValueBasedMarketSelection(use_config_thresholds=True)
        print("📊 STRATEGY THRESHOLDS (from config):")
        print(f"  Margin of Safety: {strategy.margin_of_safety * 100:.1f}%")
        print(f"  Min Edge: {strategy.min_edge_threshold * 100:.1f}%")
        print(f"  Min Confidence: {strategy.min_confidence * 100:.1f}%")
        print(f"  Min Liquidity: ${strategy.min_liquidity:,.0f}")
    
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
            result = DiagnosticResult(market.id, market.question)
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
                
                market_data = MarketData(
                    market=core_market,
                    all_outcomes=core_outcomes,
                    ohlcv=ohlcv_df,
                )
                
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
                
                # Blocking Check 3: Insufficient liquidity
                if market.liquidity and market.liquidity < strategy.min_liquidity:
                    result.blocking_reason = "insufficient_liquidity"
                    blocking_reasons["insufficient_liquidity"] = blocking_reasons.get("insufficient_liquidity", 0) + 1
                    print(f"  ❌ BLOCKED: Liquidity ${float(market.liquidity):,.0f} < ${float(strategy.min_liquidity):,.0f}")
                    print()
                    continue
                
                print(f"  ✅ Passed liquidity check (${float(market.liquidity):,.0f} >= ${float(strategy.min_liquidity):,.0f})")
                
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
                
                # 4. Estimate true probability (internal method)
                estimated_prob, prob_confidence = strategy._estimate_true_probability(
                    market_data,
                    current_price,
                )
                result.estimated_prob = estimated_prob
                result.prob_confidence = prob_confidence
                
                print(f"  Estimated Probability: {estimated_prob:.4f}")
                print(f"  Probability Confidence: {prob_confidence:.4f} ({prob_confidence * 100:.1f}%)")
                
                # Blocking Check 4: Low confidence
                if prob_confidence < strategy.min_confidence:
                    result.blocking_reason = "low_confidence"
                    blocking_reasons["low_confidence"] = blocking_reasons.get("low_confidence", 0) + 1
                    print(f"  ❌ BLOCKED: Confidence {prob_confidence:.4f} < {strategy.min_confidence:.4f}")
                    print()
                    continue
                
                print(f"  ✅ Passed confidence check ({prob_confidence:.4f} >= {strategy.min_confidence:.4f})")
                
                # 5. Calculate edge
                from polytrader.core.types import SignalDirection
                edge_calc = strategy.edge_calculator.calculate_edge(
                    strategy_probability=estimated_prob,
                    market_price=Decimal(str(current_price)),
                    direction=SignalDirection.LONG,
                    min_edge_threshold=strategy.min_edge_threshold,
                )
                result.edge_calc = edge_calc
                
                print(f"  Edge: {edge_calc.edge_percentage * 100:.2f}%")
                print(f"  Expected Value: {edge_calc.expected_value:.4f}")
                print(f"  Is Value Bet: {edge_calc.is_value_bet}")
                
                # Blocking Check 5: Not a value bet
                if not edge_calc.is_value_bet:
                    result.blocking_reason = "not_value_bet"
                    blocking_reasons["not_value_bet"] = blocking_reasons.get("not_value_bet", 0) + 1
                    print(f"  ❌ BLOCKED: Not a value bet (edge {edge_calc.edge_percentage * 100:.2f}% < {strategy.min_edge_threshold * 100:.2f}%)")
                    print()
                    continue
                
                print(f"  ✅ Passed value bet check (edge {edge_calc.edge_percentage * 100:.2f}% >= {strategy.min_edge_threshold * 100:.2f}%)")
                
                # Blocking Check 6: Margin of safety
                safety_threshold = estimated_prob * (1.0 - strategy.margin_of_safety)
                margin_met = current_price < safety_threshold
                result.margin_of_safety_check = margin_met
                
                print(f"  Safety Threshold: {safety_threshold:.4f} (price must be < {safety_threshold:.4f})")
                print(f"  Current Price: {current_price:.4f}")
                
                if not margin_met:
                    result.blocking_reason = "margin_of_safety_not_met"
                    blocking_reasons["margin_of_safety_not_met"] = blocking_reasons.get("margin_of_safety_not_met", 0) + 1
                    print(f"  ❌ BLOCKED: Margin of safety not met (price {current_price:.4f} >= {safety_threshold:.4f})")
                    print()
                    continue
                
                print(f"  ✅ Passed margin of safety check (price {current_price:.4f} < {safety_threshold:.4f})")
                
                # 6. Run full strategy analysis
                try:
                    strategy_result = strategy.analyze(core_market, market_data, context)
                    
                    if strategy_result and strategy_result.signals:
                        result.signal_generated = True
                        print(f"  ✅✅✅ SIGNAL GENERATED! ({len(strategy_result.signals)} signals)")
                        print(f"     Confidence: {strategy_result.confidence:.3f}")
                        for sig in strategy_result.signals:
                            print(f"     - {sig.direction.value} @ {sig.strength:.3f} strength")
                    else:
                        print(f"  ⚠️  Strategy returned no signals (unexpected - all checks passed)")
                
                except Exception as e:
                    result.blocking_reason = f"strategy_error: {str(e)}"
                    blocking_reasons["strategy_error"] = blocking_reasons.get("strategy_error", 0) + 1
                    print(f"  ❌ ERROR in strategy.analyze(): {e}")
                    logger.error("strategy_analysis_failed", market_id=market.id, error=str(e), exc_info=True)
            
            except Exception as e:
                result.blocking_reason = f"processing_error: {str(e)}"
                blocking_reasons["processing_error"] = blocking_reasons.get("processing_error", 0) + 1
                print(f"  ❌ Error processing market: {e}")
                logger.error("market_processing_failed", market_id=market.id, error=str(e), exc_info=True)
            
            print()
        
        # Summary
        print("=" * 80)
        print("DIAGNOSTIC SUMMARY")
        print("=" * 80)
        print(f"Total Markets Tested: {len(results)}")
        print(f"Markets with Data: {sum(1 for r in results if r.data_available)}")
        print(f"Signals Generated: {sum(1 for r in results if r.signal_generated)}")
        print()
        print("Blocking Reasons:")
        for reason, count in sorted(blocking_reasons.items(), key=lambda x: -x[1]):
            print(f"  {reason}: {count} markets")
        print()
        
        # Detailed breakdown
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
            if reason == "passed_all_checks":
                for r in group[:5]:  # Show first 5
                    print(f"  - {r.market_question[:60]}")
                    print(f"    Price: {r.primary_outcome_price:.4f}, Est Prob: {r.estimated_prob:.4f}, Edge: {r.edge_calc.edge_percentage * 100:.2f}%")
            elif reason == "low_confidence":
                for r in group[:5]:
                    print(f"  - {r.market_question[:60]}")
                    print(f"    Confidence: {r.prob_confidence:.4f} (required: {strategy.min_confidence:.4f})")
            elif reason == "not_value_bet":
                for r in group[:5]:
                    print(f"  - {r.market_question[:60]}")
                    print(f"    Edge: {r.edge_calc.edge_percentage * 100:.2f}% (required: {strategy.min_edge_threshold * 100:.2f}%)")
            elif reason == "margin_of_safety_not_met":
                for r in group[:5]:
                    print(f"  - {r.market_question[:60]}")
                    print(f"    Price: {r.primary_outcome_price:.4f}, Est Prob: {r.estimated_prob:.4f}, Safety Threshold: {r.estimated_prob * (1.0 - strategy.margin_of_safety):.4f}")
        
        print()


def main():
    parser = argparse.ArgumentParser(description='Diagnose value_based_market_selection strategy')
    parser.add_argument('--markets', type=int, default=20, help='Number of markets to test (default: 20)')
    parser.add_argument('--permissive', action='store_true', help='Use permissive thresholds (0.5% edge, 10% confidence, $500 liquidity)')
    
    args = parser.parse_args()
    
    diagnose_strategy(args.markets, args.permissive)


if __name__ == "__main__":
    main()
