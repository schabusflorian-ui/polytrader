#!/usr/bin/env python3
"""
Comprehensive end-to-end signal flow diagnostic.

Traces a signal from strategy generation through all filtering layers
to identify exact blocking points.
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.signal_aggregator import SignalAggregator
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.signals.polymarket.integrated_strategy_evaluator import IntegratedStrategyEvaluator
from polytrader.signals.polymarket.signal_to_order import SignalToOrderPipeline
from polytrader.core.models_polymarket import MarketStatus
from polytrader.risk.polymarket import PolymarketRiskManager

setup_logging()
logger = get_logger(__name__)


def diagnose_end_to_end_flow():
    """Diagnose complete signal flow from generation to order."""
    print("=" * 80)
    print("End-to-End Signal Flow Diagnostic")
    print("=" * 80)
    print()
    
    database = get_database()
    
    # Initialize components
    market_filter = MarketFilter(use_config_thresholds=True)
    signal_engine = SignalEngine(database=database, enable_caching=True, persist_results=True)
    signal_aggregator = SignalAggregator()
    strategy = ValueBasedMarketSelection(use_config_thresholds=True)
    
    # Get markets
    print("Step 1: Market Filtering")
    print("-" * 80)
    markets = market_filter.filter_markets(
        status=MarketStatus.OPEN,
        limit=5,  # Test with 5 markets
    )
    print(f"Markets filtered: {len(markets)}")
    print()
    
    if len(markets) == 0:
        print("❌ No markets available!")
        return
    
    # Create context
    context = StrategyContext(
        account_equity=Decimal("10000"),
        available_capital=Decimal("10000"),
        current_positions={},
        risk_limits=RiskLimits(
            max_position_size=Decimal("1000"),
            max_category_exposure=Decimal("5000"),
            risk_per_trade=Decimal("0.02"),
            max_drawdown=Decimal("0.20"),
        ),
        market_conditions=None,
    )
    
    # Test first market
    test_market = markets[0]
    print(f"Testing market: {test_market.question[:60]}...")
    print(f"Market ID: {test_market.id[:16]}...")
    print()
    
    # Step 2: Signal Generation
    print("Step 2: Signal Generation")
    print("-" * 80)
    results = signal_engine.generate_signals_sync(
        markets=[test_market],
        strategies=[strategy],
        context=context,
    )
    
    if not results:
        print("❌ No strategy results returned")
        return
    
    result = results[0]
    print(f"Strategy: {result.strategy_name}")
    print(f"Signals generated: {len(result.signals)}")
    print(f"Confidence: {result.confidence:.4f}")
    print(f"Metadata keys: {list(result.metadata.keys()) if result.metadata else 'None'}")
    
    if result.metadata:
        print("Metadata values:")
        for key, value in list(result.metadata.items())[:5]:
            print(f"  {key}: {value}")
    
    if not result.signals:
        print("❌ No signals in StrategyResult - strategy didn't generate signals")
        print("   This is a strategy-level issue, not a pipeline issue")
        return
    
    signal = result.signals[0]
    print(f"\nSignal details:")
    print(f"  Market ID: {signal.market_id[:16]}...")
    print(f"  Outcome ID: {signal.outcome_id[:16] if signal.outcome_id else 'None'}...")
    print(f"  Direction: {signal.direction}")
    print(f"  Strength: {signal.strength:.4f}")
    print(f"  Source: {signal.source}")
    print()
    
    # Step 3: Signal Aggregation
    print("Step 3: Signal Aggregation")
    print("-" * 80)
    aggregated_signals = signal_aggregator.aggregate(
        results,
        min_confidence=0.1,  # Very permissive
    )
    print(f"Aggregated signals: {len(aggregated_signals)}")
    
    if not aggregated_signals:
        print("❌ Signal aggregation filtered out all signals")
        return
    
    aggregated = aggregated_signals[0]
    print(f"Aggregated signal:")
    print(f"  Strength: {aggregated.strength:.4f}")
    print(f"  Confidence: {aggregated.confidence:.4f}")
    print(f"  Contributing strategies: {aggregated.contributing_strategies}")
    print()
    
    # Step 4: Integrated Evaluation
    print("Step 4: Integrated Strategy Evaluation")
    print("-" * 80)
    
    # Get entry price
    from polytrader.data.storage.repositories import OutcomeRepository
    with database.session() as session:
        outcome_repo = OutcomeRepository(session)
        outcome = outcome_repo.get(aggregated.outcome_id)
        entry_price = Decimal(str(outcome.price)) if outcome and outcome.price else Decimal("0.5")
    
    print(f"Entry price: {entry_price:.4f}")
    
    # Check what probability is being used
    print(f"\n⚠️  CRITICAL CHECK: Probability Source")
    print(f"  Strategy result confidence: {result.confidence:.4f}")
    if result.metadata and 'estimated_prob' in result.metadata:
        print(f"  Metadata estimated_prob: {result.metadata.get('estimated_prob')}")
    else:
        print(f"  ⚠️  No 'estimated_prob' in metadata!")
        print(f"  ⚠️  Integrated evaluator will use confidence as probability (WRONG!)")
    
    # Initialize integrated evaluator (with current wrong thresholds)
    from polytrader.risk.polymarket import EdgeCalculator
    integrated_evaluator = IntegratedStrategyEvaluator(
        edge_calculator=EdgeCalculator(min_edge_threshold=0.05),  # Hardcoded!
        min_edge_threshold=0.05,  # Hardcoded!
        min_confidence_score=0.6,  # Hardcoded!
        use_config_thresholds=False,  # Not using config!
    )
    
    print(f"\nIntegrated evaluator thresholds:")
    print(f"  min_edge_threshold: {integrated_evaluator.min_edge_threshold:.4f} (hardcoded 5%)")
    print(f"  min_confidence_score: {integrated_evaluator.min_confidence_score:.4f} (hardcoded 60%)")
    print(f"  ⚠️  These ignore config/strategy_thresholds.yaml!")
    
    # Convert aggregated signal to Signal for evaluation
    from polytrader.core.models import Signal as CoreSignal
    core_signal = CoreSignal(
        market_id=aggregated.market_id,
        outcome_id=aggregated.outcome_id,
        direction=aggregated.direction,
        strength=aggregated.strength,
        source="aggregated",
    )
    
    # Evaluate
    evaluation = integrated_evaluator.evaluate_strategy_signal(
        signal=core_signal,
        strategy_result=result,
        market=test_market,
        entry_price=entry_price,
        account_equity=context.account_equity,
        current_positions=context.current_positions,
    )
    
    print(f"\nEvaluation results:")
    print(f"  Is value bet: {evaluation.is_value_bet}")
    print(f"  Recommended action: {evaluation.recommended_action}")
    print(f"  Confidence score: {evaluation.confidence_score:.4f}")
    print(f"  Edge percentage: {evaluation.edge_calculation.edge_percentage:.2%}")
    print(f"  Expected value: {evaluation.edge_calculation.expected_value:.4f}")
    print(f"  Kelly fraction: {evaluation.kelly_fraction}")
    print(f"  Recommended size: {evaluation.recommended_position_size}")
    
    if not evaluation.is_value_bet:
        print(f"\n❌ BLOCKED: Not a value bet")
        print(f"   Edge: {evaluation.edge_calculation.edge_percentage:.2%}")
        print(f"   Threshold: {integrated_evaluator.min_edge_threshold:.2%}")
        print(f"   Expected value: {evaluation.edge_calculation.expected_value:.4f}")
    
    if evaluation.recommended_action == "SKIP":
        print(f"\n❌ BLOCKED: Recommended action is SKIP")
        print(f"   Confidence score: {evaluation.confidence_score:.4f}")
        print(f"   Min confidence: {integrated_evaluator.min_confidence_score:.4f}")
    
    if evaluation.recommended_position_size is None or evaluation.recommended_position_size == 0:
        print(f"\n❌ BLOCKED: Zero or None position size")
        print(f"   Kelly fraction: {evaluation.kelly_fraction}")
        print(f"   Recommended size: {evaluation.recommended_position_size}")
    
    print()
    
    # Step 5: Signal to Order Pipeline
    if evaluation.is_value_bet and evaluation.recommended_action == "TAKE":
        print("Step 5: Signal to Order Conversion")
        print("-" * 80)
        
        risk_manager = PolymarketRiskManager(database)
        signal_to_order = SignalToOrderPipeline(
            bet_sizing_engine=None,  # Will use risk manager
            risk_manager=risk_manager,
            integrated_evaluator=integrated_evaluator,
            use_integrated_evaluation=True,
        )
        
        order = signal_to_order.process_signal(
            signal=aggregated,
            account_equity=float(context.account_equity),
            current_positions=context.current_positions,
            market=test_market,
            entry_price=float(entry_price),
            strategy_result=result,
        )
        
        if order:
            print(f"✅ Order created:")
            print(f"   Quantity: {order.quantity}")
            print(f"   Price: {order.price}")
            print(f"   Side: {order.side}")
        else:
            print(f"❌ Order creation failed or was rejected")
    
    # Summary
    print("\n" + "=" * 80)
    print("Summary")
    print("=" * 80)
    print(f"Signal generated: {'✅' if result.signals else '❌'}")
    print(f"Signal aggregated: {'✅' if aggregated_signals else '❌'}")
    print(f"Is value bet: {'✅' if evaluation.is_value_bet else '❌'}")
    print(f"Recommended action: {evaluation.recommended_action}")
    print(f"Position size: {evaluation.recommended_position_size}")
    print()
    
    # Identify blocking points
    print("Blocking Points Identified:")
    if not result.signals:
        print("  1. ❌ Strategy not generating signals")
    if not aggregated_signals:
        print("  2. ❌ Signal aggregation filtering out signals")
    if not evaluation.is_value_bet:
        print("  3. ❌ Not a value bet (edge check failed)")
        print(f"     - Edge: {evaluation.edge_calculation.edge_percentage:.2%}")
        print(f"     - Threshold: {integrated_evaluator.min_edge_threshold:.2%}")
        print(f"     - ⚠️  Probability source may be wrong (using confidence instead of estimated_prob)")
    if evaluation.recommended_action == "SKIP":
        print("  4. ❌ Recommended action is SKIP (confidence check failed)")
        print(f"     - Confidence: {evaluation.confidence_score:.4f}")
        print(f"     - Threshold: {integrated_evaluator.min_confidence_score:.4f}")
    if evaluation.recommended_position_size is None or evaluation.recommended_position_size == 0:
        print("  5. ❌ Zero position size (bet sizing failed)")
        print(f"     - Kelly fraction: {evaluation.kelly_fraction}")
    
    print()
    print("=" * 80)


if __name__ == "__main__":
    diagnose_end_to_end_flow()
