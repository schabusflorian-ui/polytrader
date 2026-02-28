"""
Unit tests for MarketEfficiencyScorer and related components.

Tests efficiency score calculation, regime classification, bot detection,
and priority scoring.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pandas as pd
import pytest

from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
from polytrader.signals.polymarket.market_efficiency_scorer import (
    BotActivityScore,
    EfficiencyScore,
    MarketEfficiencyScorer,
    MarketRegime,
)


def _make_market(
    market_id: str = "test-market",
    volume_24h: Decimal = Decimal("10000"),
    liquidity: Decimal = Decimal("20000"),
    category: str | None = "politics",
) -> Market:
    return Market(
        id=market_id,
        slug=f"slug-{market_id}",
        question="Test market?",
        status=MarketStatus.OPEN,
        market_type=MarketType.BINARY,
        volume_24h=volume_24h,
        liquidity=liquidity,
        category=category,
    )


def _make_orderbook(best_bid: float, best_ask: float, timestamp=None):
    """Orderbook-like object with .best_bid_price, .best_ask_price for scorer."""
    ts = timestamp or datetime.now(timezone.utc)
    bid_val = Decimal(str(best_bid))
    ask_val = Decimal(str(best_ask))
    return SimpleNamespace(
        best_bid=bid_val,
        best_ask=ask_val,
        best_bid_price=bid_val,
        best_ask_price=ask_val,
        timestamp=ts,
    )


class TestMarketEfficiencyScorer:
    """Tests for MarketEfficiencyScorer."""

    def test_calculate_efficiency_score_returns_valid_score(self):
        """Efficiency score should be in [0, 1], regime in enum, priority in [0, 1]."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        # No orderbook -> unknown components, but still valid
        score = scorer.calculate_efficiency_score(market)
        assert isinstance(score, EfficiencyScore)
        assert 0 <= score.efficiency_score <= 1
        assert 0 <= score.bot_activity_score <= 1
        assert score.regime in MarketRegime
        assert 0 <= score.priority <= 1
        assert score.market_id == market.id

    def test_tight_spread_increases_efficiency_score(self):
        """Tight spread (e.g. < 30 bps) should yield higher efficiency score."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        # Very tight: bid 0.495, ask 0.505 -> spread 1%, mid 0.5 -> 200 bps... actually 0.01/0.5 = 2% = 200 bps.
        # Use bid 0.4985, ask 0.5015 -> spread 0.003, mid 0.5 -> 60 bps. For < 30 bps: bid 0.499, ask 0.501.
        tight = _make_orderbook(0.499, 0.501)
        wide = _make_orderbook(0.45, 0.55)
        score_tight = scorer.calculate_efficiency_score(market, orderbook=tight)
        score_wide = scorer.calculate_efficiency_score(market, orderbook=wide)
        assert score_tight.efficiency_score >= score_wide.efficiency_score
        assert score_tight.spread_efficiency >= score_wide.spread_efficiency

    def test_wide_spread_decreases_efficiency_score(self):
        """Wide spread should yield lower efficiency (opportunity)."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        wide = _make_orderbook(0.40, 0.65)  # 25% spread
        score = scorer.calculate_efficiency_score(market, orderbook=wide)
        assert score.efficiency_score < 0.6
        assert score.spread_efficiency < 0.5

    def test_regime_classification_bot_dominated(self):
        """High bot score should classify as BOT_DOMINATED (via _classify_regime)."""
        scorer = MarketEfficiencyScorer(bot_threshold=0.5)
        # We cannot easily force bot_score > 0.8 without mocking; test the classifier directly
        regime = scorer._classify_regime(efficiency_score=0.5, bot_score=0.85)
        assert regime == MarketRegime.BOT_DOMINATED

    def test_regime_classification_efficient(self):
        """High efficiency score should classify as EFFICIENT."""
        scorer = MarketEfficiencyScorer()
        regime = scorer._classify_regime(efficiency_score=0.8, bot_score=0.3)
        assert regime == MarketRegime.EFFICIENT

    def test_regime_classification_inefficient(self):
        """Low efficiency score should classify as INEFFICIENT."""
        scorer = MarketEfficiencyScorer()
        regime = scorer._classify_regime(efficiency_score=0.3, bot_score=0.2)
        assert regime == MarketRegime.INEFFICIENT

    def test_regime_classification_semi_efficient(self):
        """Mid efficiency should classify as SEMI_EFFICIENT."""
        scorer = MarketEfficiencyScorer()
        regime = scorer._classify_regime(efficiency_score=0.5, bot_score=0.3)
        assert regime == MarketRegime.SEMI_EFFICIENT

    def test_accepts_optional_kwargs(self):
        """Scorer __init__ accepts efficiency_threshold and bot_threshold."""
        scorer = MarketEfficiencyScorer(efficiency_threshold=0.8, bot_threshold=0.7)
        assert scorer.efficient_threshold == 0.8
        assert scorer.bot_threshold == 0.7

    def test_detect_bot_activity_returns_bot_activity_score(self):
        """detect_bot_activity should return BotActivityScore."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        result = scorer.detect_bot_activity(market)
        assert isinstance(result, BotActivityScore)
        assert 0 <= result.score <= 1

    def test_identify_market_regime_returns_regime(self):
        """identify_market_regime should return MarketRegime."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        regime = scorer.identify_market_regime(market)
        assert regime in MarketRegime

    def test_recommend_market_priority_returns_float_in_range(self):
        """recommend_market_priority should return float in [0, 1]."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        priority = scorer.recommend_market_priority(market)
        assert isinstance(priority, float)
        assert 0 <= priority <= 1

    def test_calculate_efficiency_score_with_ohlcv(self):
        """Scorer accepts ohlcv DataFrame and uses it for spread/price analysis."""
        scorer = MarketEfficiencyScorer()
        market = _make_market()
        # Minimal OHLCV: stable close -> higher price efficiency
        n = 24
        df = pd.DataFrame({
            "timestamp": pd.date_range("2026-01-01", periods=n, freq="5min"),
            "open": [0.5] * n,
            "high": [0.51] * n,
            "low": [0.49] * n,
            "close": [0.5] * n,
            "volume": [100.0] * n,
        })
        score = scorer.calculate_efficiency_score(market, ohlcv=df)
        assert 0 <= score.efficiency_score <= 1
        assert score.market_id == market.id


class TestMarketEfficiencyStrategy:
    """Unit tests for MarketEfficiencyStrategy (Agent 07 strategy)."""

    def test_analyze_returns_strategy_result(self):
        """Strategy.analyze returns StrategyResult and does not raise."""
        from datetime import datetime, timedelta
        from unittest.mock import Mock

        from polytrader.core.models import OHLCVBar
        from polytrader.core.models_polymarket import Market, MarketStatus, MarketType
        from polytrader.core.types import Timeframe
        from polytrader.signals.polymarket.strategies.market_efficiency_strategy import (
            MarketEfficiencyStrategy,
        )
        from polytrader.signals.polymarket.strategies.market_data import MarketData
        from polytrader.signals.polymarket.strategies.strategy_context import (
            RiskLimits,
            StrategyContext,
        )

        market = Market(
            id="strat_m1",
            slug="strat-m1",
            question="Test?",
            status=MarketStatus.OPEN,
            market_type=MarketType.BINARY,
            start_date=datetime.now(timezone.utc),
            end_date=datetime.now(timezone.utc) + timedelta(days=7),
            volume_24h=Decimal("20000"),
            liquidity=Decimal("30000"),
            category="politics",
        )
        # 15 bars so strategy can pass OHLCV check
        base = datetime.now(timezone.utc)
        outcome_id = "o1"
        ohlcv_bars = [
            OHLCVBar(
                market_id=market.id,
                outcome_id=outcome_id,
                timestamp=base + timedelta(minutes=i * 5),
                timeframe=Timeframe.MINUTE_5,
                open=Decimal("0.48"),
                high=Decimal("0.52"),
                low=Decimal("0.47"),
                close=Decimal("0.50") + Decimal(i % 3 - 1) * Decimal("0.01"),
                volume=Decimal("100"),
            )
            for i in range(15)
        ]
        outcome = Mock(id=outcome_id, slug="yes", price=Decimal("0.5"))
        market_data = MarketData(
            market=market,
            all_outcomes=[outcome],
            ohlcv_bars=ohlcv_bars,
        )
        context = StrategyContext(
            account_equity=Decimal("10000"),
            current_positions={},
            risk_limits=RiskLimits(
                max_position_size=Decimal("1000"),
                max_category_exposure=Decimal("5000"),
                risk_per_trade=Decimal("0.02"),
                max_drawdown=Decimal("0.2"),
            ),
        )
        strategy = MarketEfficiencyStrategy(
            efficiency_threshold=0.9,
            min_priority=0.1,
        )
        result = strategy.analyze(market, market_data, context)
        assert result is not None
        assert result.strategy_name == "market_efficiency_strategy"
        assert hasattr(result, "signals")
        assert hasattr(result, "metadata")
        assert "market_id" in result.metadata or result.signals
        if result.signals:
            assert result.confidence >= 0
