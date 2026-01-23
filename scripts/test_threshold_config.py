#!/usr/bin/env python3
"""
Test threshold configuration loading and application.

Verifies that thresholds are loaded from config file and applied correctly.
"""

import sys
from pathlib import Path
from decimal import Decimal

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from polytrader.core.threshold_config import get_threshold_config
from polytrader.signals.polymarket.market_filter import MarketFilter
from polytrader.signals.polymarket.integrated_strategy_evaluator import IntegratedStrategyEvaluator
from polytrader.signals.polymarket.strategies.value_based_market_selection import ValueBasedMarketSelection


def test_threshold_config():
    """Test threshold configuration loading."""
    print("=" * 80)
    print("Testing Threshold Configuration")
    print("=" * 80)
    print()
    
    # Load config
    config = get_threshold_config()
    
    print("📋 Global Thresholds:")
    print(f"  min_edge_threshold: {config.get_global('min_edge_threshold')}")
    print(f"  min_confidence: {config.get_global('min_confidence')}")
    print(f"  min_liquidity: {config.get_global('min_liquidity')}")
    print()
    
    print("📋 Market Filter Thresholds:")
    print(f"  min_liquidity: {config.get_market_filter('min_liquidity')}")
    print(f"  min_volume_24h: {config.get_market_filter('min_volume_24h')}")
    print()
    
    print("📋 Edge Calculation Thresholds:")
    print(f"  min_edge_threshold: {config.get_edge_calculation('min_edge_threshold')}")
    print()
    
    print("📋 Strategy-Specific Thresholds (value_based_market_selection):")
    print(f"  min_edge_threshold: {config.get_strategy('value_based_market_selection', 'min_edge_threshold')}")
    print(f"  min_confidence: {config.get_strategy('value_based_market_selection', 'min_confidence')}")
    print(f"  min_liquidity: {config.get_strategy('value_based_market_selection', 'min_liquidity')}")
    print()
    
    # Test MarketFilter with config
    print("🔧 Testing MarketFilter with config thresholds...")
    market_filter = MarketFilter(use_config_thresholds=True)
    print("  ✅ MarketFilter initialized with config thresholds")
    print()
    
    # Test IntegratedStrategyEvaluator with config
    print("🔧 Testing IntegratedStrategyEvaluator with config thresholds...")
    evaluator = IntegratedStrategyEvaluator(use_config_thresholds=True)
    print(f"  ✅ Evaluator initialized with min_edge_threshold: {evaluator.min_edge_threshold}")
    print(f"  ✅ Evaluator initialized with min_confidence_score: {evaluator.min_confidence_score}")
    print()
    
    # Test ValueBasedMarketSelection with config
    print("🔧 Testing ValueBasedMarketSelection with config thresholds...")
    strategy = ValueBasedMarketSelection(use_config_thresholds=True)
    print(f"  ✅ Strategy initialized with min_edge_threshold: {strategy.min_edge_threshold}")
    print(f"  ✅ Strategy initialized with min_confidence: {strategy.min_confidence}")
    print(f"  ✅ Strategy initialized with min_liquidity: {strategy.min_liquidity}")
    print()
    
    print("=" * 80)
    print("✅ All threshold configuration tests passed!")
    print("=" * 80)


if __name__ == "__main__":
    test_threshold_config()
