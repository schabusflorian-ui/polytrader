#!/usr/bin/env python3
"""
Test Query Merging Fix - Validates JSON to Model Conversion

This script tests that the _json_to_market_metrics helper properly converts
JSON dicts from the merged query back to MarketMetricsModel objects.

Usage:
    python3 scripts/diagnostic/test_query_merging_fix.py
"""

import sys
from pathlib import Path
from decimal import Decimal
from datetime import datetime

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root / "src"))

from polytrader.analytics.factors.factor_calculator import _json_to_market_metrics
from polytrader.data.storage.models import MarketMetricsModel


def test_json_to_market_metrics():
    """Test that JSON dict is properly converted to MarketMetricsModel."""

    # Simulate JSON data returned from row_to_json() in PostgreSQL
    json_data = {
        'id': 123,
        'market_id': 'test-market-123',
        'outcome_id': 'test-outcome-456',
        'timestamp': '2026-02-24T10:00:00+00:00',
        'timeframe': '5m',
        'spread_bps': '25.5',
        'liquidity_score': '85.3',
        'market_depth': '10000.50',
        'market_impact_1k': '0.05',
        'atr_14': '0.025',
        'volatility_30d': '0.15',
        'price_velocity': '0.02',
        'momentum_score': '15.5',
        'implied_probability': '0.65',
        'true_probability_estimate': '0.70',
        'edge': '0.05',
    }

    print("Testing _json_to_market_metrics conversion...")
    print(f"Input JSON keys: {list(json_data.keys())}")

    # Convert JSON to model
    try:
        metrics = _json_to_market_metrics(json_data)
        print("✓ Conversion successful")
    except Exception as e:
        print(f"✗ Conversion failed: {e}")
        return False

    # Test 1: Instance type
    if not isinstance(metrics, MarketMetricsModel):
        print(f"✗ Wrong type: expected MarketMetricsModel, got {type(metrics)}")
        return False
    print(f"✓ Instance type correct: {type(metrics).__name__}")

    # Test 2: Attribute access (the critical fix)
    try:
        liquidity = metrics.liquidity_score
        print(f"✓ Attribute access works: liquidity_score = {liquidity}")
    except AttributeError as e:
        print(f"✗ Attribute access failed: {e}")
        return False

    # Test 3: Decimal conversion
    if not isinstance(metrics.liquidity_score, Decimal):
        print(f"✗ liquidity_score should be Decimal, got {type(metrics.liquidity_score)}")
        return False
    print(f"✓ Decimal conversion works: {metrics.liquidity_score} ({type(metrics.liquidity_score).__name__})")

    # Test 4: Timestamp conversion
    if not isinstance(metrics.timestamp, datetime):
        print(f"✗ timestamp should be datetime, got {type(metrics.timestamp)}")
        return False
    print(f"✓ Datetime conversion works: {metrics.timestamp}")

    # Test 5: All critical attributes
    critical_attrs = [
        'liquidity_score', 'spread_bps', 'market_depth', 'volatility_30d',
        'momentum_score', 'implied_probability', 'edge'
    ]

    for attr in critical_attrs:
        if not hasattr(metrics, attr):
            print(f"✗ Missing attribute: {attr}")
            return False
        value = getattr(metrics, attr)
        if value is None:
            print(f"⚠ Attribute {attr} is None (might be expected)")
        else:
            print(f"✓ Attribute {attr} = {value}")

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED ✓")
    print("=" * 60)
    print("\nThe query merging fix is working correctly.")
    print("JSON dicts are properly converted to MarketMetricsModel objects.")
    print("Attribute access (e.g., metrics.liquidity_score) now works.\n")

    return True


def main():
    """Main entry point."""
    print("=" * 60)
    print("QUERY MERGING FIX VALIDATION")
    print("=" * 60)
    print()

    success = test_json_to_market_metrics()

    if not success:
        print("\n" + "=" * 60)
        print("TESTS FAILED ✗")
        print("=" * 60)
        sys.exit(1)

    sys.exit(0)


if __name__ == "__main__":
    main()
