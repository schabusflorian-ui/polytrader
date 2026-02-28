"""
Unit tests for MarketRegimeMonitor.

Tests log_market_regimes and detect_regime_changes.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.observability.market_regime_monitor import (
    MarketRegimeMonitor,
    RegimeChange,
)
from polytrader.signals.polymarket.market_efficiency_scorer import (
    EfficiencyScore,
    MarketRegime,
)


def _make_market(market_id: str = "test-market") -> Market:
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question="Test market?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        volume_24h=Decimal("10000"),
        liquidity=Decimal("20000"),
        category="politics",
    )


class TestMarketRegimeMonitor:
    """Tests for MarketRegimeMonitor."""

    def test_detect_regime_changes_first_time_returns_none(self):
        """First time we see a market, no change is reported."""
        monitor = MarketRegimeMonitor()
        change = monitor.detect_regime_changes("market-1", MarketRegime.INEFFICIENT)
        assert change is None
        assert monitor.get_previous_regime("market-1") == MarketRegime.INEFFICIENT.value

    def test_detect_regime_changes_same_regime_returns_none(self):
        """Same regime as before returns None."""
        monitor = MarketRegimeMonitor()
        monitor.detect_regime_changes("market-1", MarketRegime.INEFFICIENT)
        change = monitor.detect_regime_changes("market-1", MarketRegime.INEFFICIENT)
        assert change is None

    def test_detect_regime_changes_different_regime_returns_change(self):
        """When regime changes, returns RegimeChange and updates stored regime."""
        monitor = MarketRegimeMonitor()
        monitor.detect_regime_changes("market-1", MarketRegime.INEFFICIENT)
        change = monitor.detect_regime_changes("market-1", MarketRegime.EFFICIENT)
        assert change is not None
        assert isinstance(change, RegimeChange)
        assert change.market_id == "market-1"
        assert change.old_regime == MarketRegime.INEFFICIENT.value
        assert change.new_regime == MarketRegime.EFFICIENT.value
        assert monitor.get_previous_regime("market-1") == MarketRegime.EFFICIENT.value

    def test_log_market_regimes_with_precomputed_scores(self):
        """log_market_regimes with efficiency_scores logs distribution without error."""
        from datetime import datetime, timezone

        monitor = MarketRegimeMonitor()
        markets = [_make_market(f"m{i}") for i in range(3)]
        scores = {
            "m0": EfficiencyScore(
                market_id="m0",
                timestamp=datetime.now(timezone.utc),
                efficiency_score=0.3,
                bot_activity_score=0.2,
                spread_efficiency=0.3,
                arbitrage_tightness=0.3,
                trading_pattern_score=0.3,
                price_efficiency=0.3,
                regime=MarketRegime.INEFFICIENT,
                priority=0.8,
                efficiency_reasons=[],
                bot_indicators=[],
                recommendations=[],
            ),
            "m1": EfficiencyScore(
                market_id="m1",
                timestamp=datetime.now(timezone.utc),
                efficiency_score=0.8,
                bot_activity_score=0.3,
                spread_efficiency=0.8,
                arbitrage_tightness=0.8,
                trading_pattern_score=0.7,
                price_efficiency=0.8,
                regime=MarketRegime.EFFICIENT,
                priority=0.2,
                efficiency_reasons=[],
                bot_indicators=[],
                recommendations=[],
            ),
            "m2": EfficiencyScore(
                market_id="m2",
                timestamp=datetime.now(timezone.utc),
                efficiency_score=0.5,
                bot_activity_score=0.5,
                spread_efficiency=0.5,
                arbitrage_tightness=0.5,
                trading_pattern_score=0.5,
                price_efficiency=0.5,
                regime=MarketRegime.SEMI_EFFICIENT,
                priority=0.5,
                efficiency_reasons=[],
                bot_indicators=[],
                recommendations=[],
            ),
        }
        # Should not raise; logs distribution
        monitor.log_market_regimes(markets, efficiency_scores=scores)
