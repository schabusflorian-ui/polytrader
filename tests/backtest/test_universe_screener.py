"""
Tests for the universe screener component.

Tests the fast pre-filtering of markets into tiers and
strategy assignment logic without requiring a live database.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from polytrader.backtest.universe_screener import (
    MarketScreeningResult,
    ScreeningConfig,
    ScreeningTier,
    UniverseScreener,
    UniverseScreeningReport,
)


class TestMarketScreeningResult:
    """Tests for the MarketScreeningResult dataclass."""

    def test_tier_1_market(self):
        result = MarketScreeningResult(
            market_id="market_1",
            category="politics",
            status="open",
            tier=ScreeningTier.TIER_1,
            daily_bar_count=60,
            avg_daily_volume=1000.0,
            volatility_daily=0.02,
            last_bar_age_hours=12.0,
            activity_score=0.8,
            data_quality_score=0.9,
        )
        assert result.tier == ScreeningTier.TIER_1
        assert result.activity_score == 0.8

    def test_excluded_market(self):
        result = MarketScreeningResult(
            market_id="market_dead",
            category=None,
            status="resolved",
            tier=ScreeningTier.EXCLUDED,
            daily_bar_count=0,
        )
        assert result.tier == ScreeningTier.EXCLUDED
        assert result.daily_bar_count == 0

    def test_frozen_dataclass(self):
        result = MarketScreeningResult(
            market_id="m1",
            category="crypto",
            status="open",
            tier=ScreeningTier.TIER_2,
        )
        with pytest.raises(AttributeError):
            result.tier = ScreeningTier.TIER_1  # type: ignore


class TestScreeningConfig:
    """Tests for ScreeningConfig defaults and validation."""

    def test_default_config(self):
        config = ScreeningConfig()
        assert config.tier_1_min_bars == 30
        assert config.tier_1_min_volume == 500.0
        assert config.chunk_size == 5000

    def test_custom_thresholds(self):
        config = ScreeningConfig(
            tier_1_min_bars=50,
            tier_1_min_volume=1000.0,
            tier_1_min_volatility=0.01,
        )
        assert config.tier_1_min_bars == 50
        assert config.tier_1_min_volume == 1000.0


class TestUniverseScreenerClassification:
    """Tests for the market classification logic (no database required)."""

    def setup_method(self):
        """Create a screener with no database."""
        self.config = ScreeningConfig()
        # We test _classify_market directly — it doesn't touch the DB
        self.screener = UniverseScreener.__new__(UniverseScreener)
        self.screener.config = self.config

    def test_classify_tier_1_market(self):
        """Active, liquid, volatile market → Tier 1."""
        metrics = {
            "category": "politics",
            "status": "open",
            "liquidity": 5000.0,
            "volume_total": 100000.0,
            "daily_bar_count": 60,
            "price_range": 0.3,
            "avg_daily_volume": 2000.0,
            "volatility_daily": 0.02,
            "last_bar_age_hours": 6.0,
            "outcome_count": 2,
            "end_date": datetime.now(timezone.utc) + timedelta(days=30),
        }
        result = self.screener._classify_market("m1", metrics)
        assert result.tier == ScreeningTier.TIER_1
        assert result.activity_score > 0.5
        assert result.days_to_resolution is not None
        assert result.days_to_resolution > 0

    def test_classify_tier_2_market(self):
        """Moderate activity, lower volume → Tier 2."""
        metrics = {
            "category": "crypto",
            "status": "open",
            "liquidity": 500.0,
            "volume_total": 5000.0,
            "daily_bar_count": 20,
            "price_range": 0.1,
            "avg_daily_volume": 100.0,
            "volatility_daily": 0.003,  # Below Tier 1 volatility threshold
            "last_bar_age_hours": 48.0,
            "outcome_count": 2,
        }
        result = self.screener._classify_market("m2", metrics)
        assert result.tier == ScreeningTier.TIER_2

    def test_classify_tier_3_market(self):
        """Some data but very thin → Tier 3."""
        metrics = {
            "category": "sports",
            "status": "open",
            "liquidity": 10.0,
            "volume_total": 100.0,
            "daily_bar_count": 5,
            "price_range": 0.01,
            "avg_daily_volume": 5.0,
            "volatility_daily": 0.001,
            "last_bar_age_hours": 500.0,
            "outcome_count": 2,
        }
        result = self.screener._classify_market("m3", metrics)
        assert result.tier == ScreeningTier.TIER_3

    def test_classify_excluded_no_data(self):
        """No OHLCV data at all → Excluded."""
        metrics = {
            "category": None,
            "status": "open",
            "liquidity": 0.0,
            "volume_total": 0.0,
            "daily_bar_count": 0,
        }
        result = self.screener._classify_market("m_dead", metrics)
        assert result.tier == ScreeningTier.EXCLUDED

    def test_activity_score_components(self):
        """Activity score correctly weights volume, vol, and recency."""
        # High volume, high vol, very recent
        metrics = {
            "category": "crypto",
            "status": "open",
            "liquidity": 10000.0,
            "volume_total": 500000.0,
            "daily_bar_count": 90,
            "price_range": 0.5,
            "avg_daily_volume": 10000.0,  # Saturates at 5k
            "volatility_daily": 0.10,  # Saturates at 5%
            "last_bar_age_hours": 1.0,  # Very recent
            "outcome_count": 3,
        }
        result = self.screener._classify_market("m_active", metrics)
        # All components near max → activity_score near 1.0
        assert result.activity_score > 0.9

    def test_days_to_resolution_calculation(self):
        """Days to resolution computed from end_date."""
        future = datetime.now(timezone.utc) + timedelta(days=45)
        metrics = {
            "category": "politics",
            "status": "open",
            "liquidity": 0.0,
            "volume_total": 0.0,
            "daily_bar_count": 0,
            "end_date": future,
        }
        result = self.screener._classify_market("m_future", metrics)
        assert result.days_to_resolution is not None
        assert 44 < result.days_to_resolution < 46


class TestStrategyScoring:
    """Tests for _score_market_for_strategy."""

    def test_excluded_category(self):
        """Market in excluded category gets score 0."""
        result = MarketScreeningResult(
            market_id="m1",
            category="sports",
            status="open",
            tier=ScreeningTier.TIER_1,
            activity_score=0.9,
            data_quality_score=0.9,
        )
        prefs = {
            "categories_preferred": [],
            "categories_excluded": ["sports"],
            "min_liquidity": 0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": None,
            "min_time_to_close_hours": None,
        }
        score = UniverseScreener._score_market_for_strategy(result, prefs)
        assert score == 0.0

    def test_preferred_category_bonus(self):
        """Market in preferred category gets bonus score."""
        result = MarketScreeningResult(
            market_id="m1",
            category="politics",
            status="open",
            tier=ScreeningTier.TIER_1,
            activity_score=0.5,
            data_quality_score=0.5,
            liquidity=1000.0,
            avg_daily_volume=500.0,
        )
        prefs_no_pref = {
            "categories_preferred": [],
            "categories_excluded": [],
            "min_liquidity": 0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": None,
            "min_time_to_close_hours": None,
        }
        prefs_with_pref = {
            "categories_preferred": ["politics"],
            "categories_excluded": [],
            "min_liquidity": 0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": None,
            "min_time_to_close_hours": None,
        }
        score_no = UniverseScreener._score_market_for_strategy(result, prefs_no_pref)
        score_yes = UniverseScreener._score_market_for_strategy(result, prefs_with_pref)
        assert score_yes > score_no

    def test_liquidity_filter(self):
        """Market below min liquidity gets score 0."""
        result = MarketScreeningResult(
            market_id="m1",
            category="crypto",
            status="open",
            tier=ScreeningTier.TIER_1,
            activity_score=0.9,
            liquidity=50.0,
        )
        prefs = {
            "categories_preferred": [],
            "categories_excluded": [],
            "min_liquidity": 100.0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": None,
            "min_time_to_close_hours": None,
        }
        score = UniverseScreener._score_market_for_strategy(result, prefs)
        assert score == 0.0

    def test_time_horizon_filter(self):
        """Market outside time horizon gets score 0."""
        result = MarketScreeningResult(
            market_id="m1",
            category="crypto",
            status="open",
            tier=ScreeningTier.TIER_1,
            activity_score=0.9,
            liquidity=1000.0,
            days_to_resolution=365.0,  # 1 year away
        )
        prefs = {
            "categories_preferred": [],
            "categories_excluded": [],
            "min_liquidity": 0,
            "min_volume_24h": 0,
            "max_time_to_close_hours": 720.0,  # Max 30 days
            "min_time_to_close_hours": None,
        }
        score = UniverseScreener._score_market_for_strategy(result, prefs)
        assert score == 0.0


class TestUniverseScreeningReport:
    """Tests for the screening report."""

    def test_tier_property_accessors(self):
        report = UniverseScreeningReport()
        report.results["m1"] = MarketScreeningResult(
            market_id="m1", category="a", status="open", tier=ScreeningTier.TIER_1
        )
        report.results["m2"] = MarketScreeningResult(
            market_id="m2", category="b", status="open", tier=ScreeningTier.TIER_2
        )
        report.results["m3"] = MarketScreeningResult(
            market_id="m3", category="c", status="open", tier=ScreeningTier.EXCLUDED
        )

        assert len(report.tier_1_markets) == 1
        assert len(report.tier_2_markets) == 1

    def test_strategy_assignment_retrieval(self):
        report = UniverseScreeningReport()
        report.strategy_assignments = {
            "strategy_a": [("m1", 0.9), ("m2", 0.7), ("m3", 0.5)],
        }
        markets = report.get_markets_for_strategy("strategy_a")
        assert markets == ["m1", "m2", "m3"]  # Sorted by score desc

    def test_empty_strategy_assignment(self):
        report = UniverseScreeningReport()
        markets = report.get_markets_for_strategy("nonexistent")
        assert markets == []
