#!/usr/bin/env python3
"""
Diagnostic script for Agent 4 strategies.

Tests all Agent 4 strategies with real markets to identify why they're not generating signals.
Logs detailed information about blocking conditions, data availability, and threshold checks.
"""

import sys
import os
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timedelta
from typing import Optional

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from polytrader.core.logging import get_logger
from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.data.storage import get_database
from polytrader.data.storage.repositories import MarketRepository
from polytrader.data.storage.models import MarketModel
from polytrader.signals.polymarket.strategies.information_asymmetry_strategy import InformationAsymmetryStrategy
from polytrader.signals.polymarket.strategies.whale_following_strategy import WhaleFollowingStrategy
from polytrader.signals.polymarket.strategies.information_flow_strategy import InformationFlowStrategy
from polytrader.signals.polymarket.strategies.predictive_orderflow_strategy import PredictiveOrderFlowStrategy
from polytrader.signals.polymarket.strategies.market_data import MarketData
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.analytics.factors.factor_calculator import FactorCalculator
from polytrader.analytics.factors.factor_calculator import MarketFactors

logger = get_logger(__name__)


def get_sample_markets(limit: int = 20) -> list[Market]:
    """Get sample markets from database."""
    database = get_database()
    with database.session() as session:
        market_repo = MarketRepository(session)
        # Get open markets with liquidity
        market_models = market_repo.list_open(limit=limit)
        # Convert MarketModel to Market
        markets = []
        for model in market_models:
            market = Market(
                id=model.id,
                slug=model.slug,
                question=model.question,
                description=model.description,
                category=model.category,
                status=MarketStatus(model.status) if model.status else MarketStatus.OPEN,
                market_type=MarketType(model.market_type) if model.market_type else MarketType.BINARY,
                start_date=model.start_date,
                end_date=model.end_date,
                resolution_date=model.resolution_date,
                resolved_outcome_id=model.resolved_outcome_id,
                volume_total=model.volume_total or 0,
                volume_24h=model.volume_24h or 0,
                liquidity=model.liquidity or 0,
            )
            markets.append(market)
        return markets


def build_market_data(market: Market) -> MarketData:
    """Build MarketData for a market."""
    # Simplified - in production this would load OHLCV, orderbook, etc.
    from polytrader.core.models_polymarket import Outcome
    
    # Get outcomes from database
    outcomes = []
    if market.id:
        database = get_database()
        with database.session() as session:
            from polytrader.data.storage.models import OutcomeModel
            from sqlalchemy.orm import Session
            outcome_models = session.query(OutcomeModel).filter(OutcomeModel.market_id == market.id).all()
            # Convert OutcomeModel to Outcome
            for model in outcome_models:
                outcome = Outcome(
                    id=model.id,
                    market_id=model.market_id,
                    name=model.name,
                    clob_token_id=model.clob_token_id,
                    price=model.price,
                    resolved_price=model.resolved_price,
                    is_winning=model.is_winning,
                )
                outcomes.append(outcome)
    
    return MarketData(
        market=market,
        all_outcomes=outcomes,
        ohlcv=None,
        ohlcv_by_outcome={},
        ohlcv_by_timeframe={},
        orderbook=None,
        orderbook_by_outcome={},
        orderbook_history=[],
        indicators={},
        external_data=None,
    )


def get_factor_scores(market: Market, outcome_id: Optional[str] = None) -> Optional[MarketFactors]:
    """Get factor scores for a market."""
    try:
        factor_calculator = FactorCalculator()
        if not outcome_id and market.outcomes:
            outcome_id = market.outcomes[0].id
        
        if not outcome_id:
            logger.warning(f"No outcome_id for market {market.id}")
            return None
        
        factors = factor_calculator.calculate_factors_sync(
            market=market,
            outcome_id=outcome_id,
        )
        return factors
    except Exception as e:
        logger.warning(f"Failed to calculate factors for {market.id}: {e}")
        return None


def test_strategy(
    strategy_name: str,
    strategy,
    markets: list[Market],
    verbose: bool = True,
) -> dict:
    """Test a strategy on multiple markets and report results."""
    results = {
        "strategy": strategy_name,
        "total_markets": len(markets),
        "signals_generated": 0,
        "no_factor_scores": 0,
        "blocking_reasons": {},
        "factor_availability": {
            "smart_money": 0,
            "whale_activity": 0,
            "flow_imbalance": 0,
            "quality": 0,
            "momentum": 0,
            "liquidity": 0,
        },
        "threshold_violations": {},
    }
    
    for market in markets:
        if verbose:
            print(f"\n{'='*80}")
            print(f"Testing {strategy_name} on market: {market.id}")
            if hasattr(market, 'question'):
                print(f"  Question: {market.question}")
        
        # Build market data
        market_data = build_market_data(market)
        
        # Get factor scores
        outcome_id = None
        if market_data.all_outcomes:
            outcome_id = market_data.all_outcomes[0].id
        
        factor_scores = get_factor_scores(market, outcome_id)
        
        # Track factor availability
        if factor_scores:
            if factor_scores.smart_money_factor is not None:
                results["factor_availability"]["smart_money"] += 1
            if factor_scores.whale_activity_factor is not None:
                results["factor_availability"]["whale_activity"] += 1
            if factor_scores.flow_imbalance_factor is not None:
                results["factor_availability"]["flow_imbalance"] += 1
            if factor_scores.quality_factor is not None:
                results["factor_availability"]["quality"] += 1
            if factor_scores.momentum_factor is not None:
                results["factor_availability"]["momentum"] += 1
            if factor_scores.liquidity_factor is not None:
                results["factor_availability"]["liquidity"] += 1
        else:
            results["no_factor_scores"] += 1
            if verbose:
                print(f"  ❌ No factor scores available")
        
        # Build context
        context = StrategyContext(
            account_equity=Decimal("100000"),
            current_positions={},
            risk_limits=RiskLimits(
                max_position_size=Decimal("10000"),
                max_category_exposure=Decimal("50000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.20"),
            ),
            available_capital=Decimal("100000"),
            factor_scores=factor_scores,
        )
        
        # Run strategy
        try:
            result = strategy.analyze(market, market_data, context)
            
            if result.signals:
                results["signals_generated"] += 1
                if verbose:
                    print(f"  ✅ SIGNAL GENERATED!")
                    for signal in result.signals:
                        print(f"    Direction: {signal.direction.value}")
                        print(f"    Confidence: {signal.confidence:.2f}")
            else:
                # Track blocking reason
                reason = result.metadata.get("reason", "Unknown")
                results["blocking_reasons"][reason] = results["blocking_reasons"].get(reason, 0) + 1
                
                if verbose:
                    print(f"  ❌ No signal: {reason}")
                    if factor_scores:
                        print(f"    Factors:")
                        print(f"      smart_money: {factor_scores.smart_money_factor}")
                        print(f"      whale_activity: {factor_scores.whale_activity_factor}")
                        print(f"      flow_imbalance: {factor_scores.flow_imbalance_factor}")
                        print(f"      quality: {factor_scores.quality_factor}")
                        if hasattr(factor_scores, 'momentum_factor'):
                            print(f"      momentum: {factor_scores.momentum_factor}")
                        if hasattr(factor_scores, 'liquidity_factor'):
                            print(f"      liquidity: {factor_scores.liquidity_factor}")
        except Exception as e:
            logger.error(f"Error testing {strategy_name} on {market.id}: {e}", exc_info=True)
            if verbose:
                print(f"  ❌ ERROR: {e}")
    
    return results


def print_summary(results: dict):
    """Print summary of test results."""
    print(f"\n{'='*80}")
    print(f"SUMMARY: {results['strategy']}")
    print(f"{'='*80}")
    print(f"Total markets tested: {results['total_markets']}")
    print(f"Signals generated: {results['signals_generated']}")
    print(f"Markets with no factor scores: {results['no_factor_scores']}")
    print(f"\nFactor Availability:")
    for factor, count in results['factor_availability'].items():
        pct = (count / results['total_markets']) * 100 if results['total_markets'] > 0 else 0
        print(f"  {factor}: {count}/{results['total_markets']} ({pct:.1f}%)")
    print(f"\nBlocking Reasons:")
    for reason, count in sorted(results['blocking_reasons'].items(), key=lambda x: -x[1]):
        print(f"  {reason}: {count}")


def main():
    """Main diagnostic function."""
    print("Agent 4 Strategy Diagnostic Tool")
    print("=" * 80)
    
    # Get sample markets
    print("\nLoading sample markets...")
    markets = get_sample_markets(limit=20)
    print(f"Loaded {len(markets)} markets")
    
    if not markets:
        print("❌ No markets found. Check database connection and market data.")
        return
    
    # Initialize strategies
    strategies = {
        "information_asymmetry": InformationAsymmetryStrategy(
            min_smart_money_factor=0.1,  # Very permissive
            min_quality_factor=0.1,
            divergence_threshold=0.01,  # Very permissive
        ),
        "whale_following": WhaleFollowingStrategy(
            min_smart_money=0.1,
            min_whale_activity=0.1,
        ),
        "information_flow": InformationFlowStrategy(
            min_momentum_factor=0.1,
            min_leader_win_rate=0.1,
        ),
        "predictive_orderflow": PredictiveOrderFlowStrategy(
            min_whale_flow_imbalance=0.1,
            min_informed_score=0.1,
        ),
    }
    
    # Test each strategy
    all_results = {}
    for strategy_name, strategy in strategies.items():
        print(f"\n{'='*80}")
        print(f"Testing {strategy_name}...")
        print(f"{'='*80}")
        results = test_strategy(strategy_name, strategy, markets, verbose=True)
        all_results[strategy_name] = results
        print_summary(results)
    
    # Overall summary
    print(f"\n{'='*80}")
    print("OVERALL SUMMARY")
    print(f"{'='*80}")
    total_signals = sum(r["signals_generated"] for r in all_results.values())
    total_markets = len(markets)
    print(f"Total markets tested: {total_markets}")
    print(f"Total signals generated: {total_signals}")
    print(f"Signal rate: {(total_signals / (len(strategies) * total_markets)) * 100:.2f}%")
    
    print(f"\nRecommendations:")
    if total_signals == 0:
        print("  ❌ CRITICAL: No signals generated. Issues to fix:")
        print("    1. Factor scores may not be populated - check FactorCalculator")
        print("    2. Thresholds may be too restrictive - check strategy parameters")
        print("    3. Data may be missing - check database tables (whale_position_snapshots, etc.)")
    else:
        print(f"  ✅ Strategies are generating signals ({total_signals} total)")


if __name__ == "__main__":
    main()
