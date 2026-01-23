#!/usr/bin/env python3
"""Test strategy logging to see what's happening."""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.logging import setup_logging, get_logger
from polytrader.data.storage import get_database
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.signal_engine import SignalEngine
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection
from polytrader.signals.polymarket.strategies.strategy_context import StrategyContext, RiskLimits
from polytrader.core.models_polymarket import MarketStatus

# Set up logging with DEBUG level
import logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(levelname)s [%(name)s] %(message)s',
)

setup_logging()
logger = get_logger(__name__)

database = get_database()

# Get a market
market_filter = MarketFilter(use_config_thresholds=True)
markets = market_filter.filter_markets(status=MarketStatus.OPEN, limit=1)

if not markets:
    print("No markets found!")
    sys.exit(1)

market = markets[0]
print(f"\n{'='*80}")
print(f"Testing Market: {market.question[:70]}")
print(f"{'='*80}")
print(f"Market ID: {market.id[:32]}...")
print(f"Liquidity: {market.liquidity}")
print(f"Category: {market.category}")
print()

# Create strategy
strategy = ValueBasedMarketSelection(use_config_thresholds=True)
print(f"Strategy Configuration:")
print(f"  min_edge_threshold: {strategy.min_edge_threshold}")
print(f"  min_confidence: {strategy.min_confidence}")
print(f"  min_liquidity: {strategy.min_liquidity}")
print(f"  margin_of_safety: {strategy.margin_of_safety}")
print(f"  lookback_period: {strategy.lookback_period}")
print(f"  use_category_priors: {strategy.use_category_priors}")
print(f"  prior_calculator initialized: {strategy.prior_calculator is not None}")
print(f"  feature_extractor initialized: {strategy.feature_extractor is not None}")
print()

# Create context
context = StrategyContext(
    account_equity=Decimal('10000'),
    available_capital=Decimal('10000'),
    current_positions={},
    risk_limits=RiskLimits(
        max_position_size=Decimal('1000'),
        max_category_exposure=Decimal('5000'),
        risk_per_trade=Decimal('0.02'),
        max_drawdown=Decimal('0.20'),
    ),
)

# Generate signal
print(f"{'='*80}")
print("Generating Signal...")
print(f"{'='*80}\n")

signal_engine = SignalEngine(database=database, enable_caching=True, persist_results=True)
results = signal_engine.generate_signals_sync([market], [strategy], context)

if results:
    result = results[0]
    print(f"\n{'='*80}")
    print("Result Summary:")
    print(f"{'='*80}")
    print(f"Signals generated: {len(result.signals)}")
    print(f"Confidence: {result.confidence:.4f}")
    print(f"Market conditions: {result.market_conditions}")
    if result.metadata:
        print(f"\nMetadata:")
        for k, v in result.metadata.items():
            print(f"  {k}: {v}")
    
    if len(result.signals) == 0:
        print(f"\n{'='*80}")
        print("⚠️  NO SIGNALS GENERATED")
        print(f"{'='*80}")
        print("\nCheck the debug logs above to see where the strategy rejected this market.")
else:
    print("No results returned!")
